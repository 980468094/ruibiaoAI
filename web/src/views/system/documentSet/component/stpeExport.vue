<template>
  <div class="config-container">
    <!-- 样式模板区域 -->
    <div class="template-section">
      <h3>样式模板：</h3>
      <div class="template-list">
        <img v-for="(template, index) in templates" :key="index" :src="template.img" type="default"
          @click="selectTemplate(template.name)"
          :class="{ 'selected-template': selectedTemplateIndex === template.name, 'template-img': true }">
        </img>
      </div>
    </div>

    <!-- 各级标题及正文格式设置区域 -->
    <div class="format-section">
      <div class="format-item" v-for="(item, index) in formatItems" :key="index">
        <div class="item-label">{{ item.label }}</div>
        <el-select v-model="item.fontFamily" placeholder="请选择字体">
          <el-option label="宋体" value="宋体"></el-option>
          <el-option label="黑体" value="黑体"></el-option>
          <el-option label="楷体" value="楷体"></el-option>
          <el-option label="微软雅黑" value="微软雅黑"></el-option>
        </el-select>
        <el-select v-model="item.fontSize" placeholder="请选择字号">
          <el-option label="二号" value="22"></el-option>
          <el-option label="小二" value="18"></el-option>
          <el-option label="三号" value="16"></el-option>
          <el-option label="小三" value="15"></el-option>
        <el-option label="四号" value="14"></el-option>
        <el-option label="小四" value="12"></el-option>
        <el-option label="五号" value="10.5"></el-option>
        <el-option label="小五" value="9"></el-option>
        </el-select>
        <el-select v-model="item.textAlign" placeholder="请选择对齐方式">
          <el-option label="左对齐" value="left"></el-option>
          <el-option label="居中对齐" value="center"></el-option>
          <el-option label="右对齐" value="right"></el-option>
          <!-- <el-option label="两端对齐" value="两端对齐"></el-option> -->
          <!-- <el-option label="分散对齐" value="分散对齐"></el-option> -->
        </el-select>
         <el-tooltip
        class="box-item"
        effect="dark"
        content="加粗"
        placement="top-start"
      >
               <el-checkbox-button v-model="item.bold">B</el-checkbox-button>
      </el-tooltip>
  <el-tooltip
        class="box-item"
        effect="dark"
        content="斜体"
        placement="top-start"
      >
        <el-checkbox-button style="margin-left: 5px;" v-model="item.italic">I</el-checkbox-button>
        </el-tooltip>

        <!-- <el-select v-model="item.textAlign" placeholder="请选择对齐方式">
          <el-option label="固定值" value="left"></el-option>
          <el-option label="居中" value="center"></el-option>
          <el-option label="右对齐" value="right"></el-option>
        </el-select>
        <el-input-number style="width: 80px;" v-model="item.indent" :min="0"
          controls-position="right"></el-input-number>
        傍 -->
        行间距
        <el-input-number style="width: 120px;" v-model="item.lineSpacing" :min="0"
          controls-position="right"></el-input-number>
        <!-- 字符
        <el-switch v-model="item.first_line_indent" inline-prompt active-text="标题" inactive-text="文本" /> -->
        <!-- 序号
        <el-select v-model="item.indentUnit" placeholder="单位">
          <el-option label="无序号" value="字符"></el-option>
          <el-option label="有序号" value="厘米"></el-option>
        </el-select> -->
      </div>
    </div>
   
    <!-- 页面设置区域 -->
    <div class="page-section">
      <!-- <div class="page-item">
        <div class="item-label">尺寸方向：</div>
        <el-select v-model="page.size" placeholder="请选择尺寸">
          <el-option label="A4" value="A4"></el-option>
          <el-option label="A3" value="A3"></el-option>
        </el-select>
        <el-select v-model="page.direction" placeholder="请选择方向">
          <el-option label="纵向" value="portrait"></el-option>
          <el-option label="横向" value="landscape"></el-option>
        </el-select>
      </div> -->
      <div class="page-item">
        <div class="item-label">页面边距：</div>
        <span>上</span>
        <el-input-number style="width: 100px;" v-model="page.margin.top" :min="0" label="上"
          controls-position="right"></el-input-number>
        <span>cm</span>
        <span>下</span>
        <el-input-number style="width: 100px;" v-model="page.margin.bottom" :min="0" label="下"
          controls-position="right"></el-input-number>
        <span>cm</span>
        <span>左</span>
        <el-input-number style="width: 100px;" v-model="page.margin.left" :min="0" label="左"
          controls-position="right"></el-input-number>
        <span>cm</span>
        <span>右</span>
        <el-input-number style="width: 100px;" v-model="page.margin.right" :min="0" label="右"
          controls-position="right"></el-input-number>
        <span>cm</span>
      </div>
    </div>
    <div style="color: red;">本标书由AI生成，需要人工审核，请注意甄别</div>
    <!-- 操作按钮 -->
    <div class="button-section">

      <!-- <el-button>取消</el-button> -->
      <el-button @click="close">取消</el-button>
      <el-button type="primary" @click="exportDoc">方案导出</el-button>
    </div>
  </div>
  <el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;" title="" v-model="dialogVisiable" width="30%" top="0" @close="closeDialog">
    <div class="flex dc_dialog">
      <div style="color: #71B0F9;font-size: 16px;font-weight: 600;">投标文件导出</div>
      <div>{{ exportingFileName || '投标文件' }}</div>
      <el-progress type="circle" :percentage="progressPercent" color="#71B0F9"/>
      <div>招标文件导出可能需要20-60秒，请耐心等待</div>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue';
import ysmb from '/@/assets/img/documentSet/ysmb.png'
import ysmb1 from '/@/assets/img/documentSet/ysmb1.png'
import ysmb2 from '/@/assets/img/documentSet/ysmb2.png'
import ysmb3 from '/@/assets/img/documentSet/ysmb3.png'
import * as fileApi from '/@/views/system/documentSet/api';
import { Session } from '/@/utils/storage';
import { getBaseURL } from '/@/utils/baseUrl';
import { ElMessage } from 'element-plus';
import { documentInfo } from '/@/stores/documentSetInfo'
const documentInfoStore = documentInfo()

const emit = defineEmits(['closeDialog']);

const close = function (id: number) {
  emit('closeDialog')
}

// 进度条百分比
const progressPercent = ref(0);

// 当前正在导出的文件名
const exportingFileName = ref('');

// 导出状态管理
const isExporting = ref(false);
const abortController = ref<AbortController | null>(null);
const progressInterval = ref<number | null>(null);

// 模拟进度条缓慢累加的函数
const updateProgress = (): Promise<void> => {
  return new Promise((resolve) => {
    // 清除之前的定时器
    if (progressInterval.value) {
      clearInterval(progressInterval.value);
    }
    
    progressInterval.value = window.setInterval(() => {
      // 如果进度还没到90%，继续增加
      if (progressPercent.value < 90) {
        // 随机增加1-5%的进度，模拟缓慢累加
        progressPercent.value += Math.floor(Math.random() * 5) + 1;
      } else {
        // 到达90%后，暂停增加，等待实际导出完成
        if (progressInterval.value) {
          clearInterval(progressInterval.value);
          progressInterval.value = null;
        }
        resolve();
      }
    }, 500); // 每500毫秒更新一次进度
  });
}

// 取消导出操作
const cancelExport = () => {
  // 取消fetch请求
  if (abortController.value) {
    abortController.value.abort();
    abortController.value = null;
  }
  
  // 清除进度条定时器
  if (progressInterval.value) {
    clearInterval(progressInterval.value);
    progressInterval.value = null;
  }
  
  // 重置状态
  isExporting.value = false;
  progressPercent.value = 0;
  dialogVisiable.value = false;
  
  ElMessage.info('导出操作已取消');
}
// 样式模板数据 
const templates = reactive([
  { name: 'template1', img: ysmb },
  { name: 'template2', img: ysmb1 },
  { name: 'template3', img: ysmb2 },
  // { name: '模板4', img: ysmb3 },

]);
const selectedTemplateIndex = ref('template1');

// 选择模板
const selectTemplate = (index: string) => {
  selectedTemplateIndex.value = index;
};

// 格式设置项数据
const formatItems = reactive([
  {
    label: '一级标题：',
    fontFamily: '宋体',
    fontSize: '18',
    textAlign: 'left',
    bold: true,
    indent: 0,
    indentUnit: '字符',
    lineSpacing: 27,
    italic: false
  },
  {
    label: '二级标题：',
    fontFamily: '宋体',
    fontSize: '15',
    textAlign: 'left',
    bold: true,
    indent: 0,
    lineSpacing: 22.5,
    italic: false,
    indentUnit: '字符',
  },
  {
    label: '三级标题：',
    fontFamily: '宋体',
    fontSize: '12',
    textAlign: 'left',
    bold: true,
    indent: 0,
      lineSpacing: 18,
    indentUnit: '字符',
    italic: false
  },
  {
    label: '四级标题：',
    fontFamily: '宋体',
    fontSize: '12',
    textAlign: 'left',
    bold: true,
    indent: 0,
      lineSpacing: 18,
    indentUnit: '字符',
    italic: false
  },
  {
    label: '五级标题：',
    fontFamily: '宋体',
    fontSize: '12',
    textAlign: 'left',
    bold: true,
    indent: 0,
      lineSpacing: 18,
    indentUnit: '字符',
    italic: false
  },
  {
    label: '段落正文：',
    fontFamily: '宋体',
    fontSize: '12',
    textAlign: 'left',
    bold: false,
    indent: 0,
    lineSpacing: 18,
    indentUnit: '字符',
    italic: false
  },
  {
    label: '表格正文：',
    fontFamily: '宋体',
    fontSize: '10.5',
    textAlign: 'center',
    bold: false,
    indent: 0,
    lineSpacing: 15.75,
    indentUnit: '字符',
    italic: false
  },
]);
const mapFormatItem = (item: any) => {
  return {
    font: item.fontFamily,
    font_size: Number(item.fontSize),
    alignment: item.textAlign,
    bold: item.bold,
    italic:item.italic,
    line_spacing: item.lineSpacing,
    first_line_indent: item.label.includes('标题') || item.label === '表格正文：' ? 0 : 2
  };
};
const exportDoc = async () => {
  const config = {
    heading_1: mapFormatItem(formatItems[0]),
    heading_2: mapFormatItem(formatItems[1]),
    heading_3: mapFormatItem(formatItems[2]),
    heading_4: mapFormatItem(formatItems[3]),
    heading_5: mapFormatItem(formatItems[4]),
    paragraph: mapFormatItem(formatItems[5]),
    table_text: mapFormatItem(formatItems[6]),
    page: {
      size: page.size,
      orientation: page.direction,
      margin: { ...page.margin }
    },
    normal: {
      // font_name: '微软雅黑',
      font_size: 12,
      bold: false
    },
    heading_numbering_template: selectedTemplateIndex.value
  };
 
  try {
    // 重置状态
    progressPercent.value = 0;
    isExporting.value = true;
    dialogVisiable.value = true;
    
    // 创建AbortController用于取消请求
    abortController.value = new AbortController();
    
    // 开始模拟进度更新
    const progressPromise = updateProgress();
    
    // 使用原生fetch API直接获取二进制文件，避免axios拦截器干扰
    const response = await fetch(getBaseURL()+'api/exportbid/', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `JWT ${Session.get('token')}`
      },
      body: JSON.stringify({task_id:documentInfoStore.task_id,config}),
      signal: abortController.value.signal // 添加signal参数
    })
    
    if (!response.ok) {
      throw new Error(`导出失败：${response.statusText}`);
    }
    // 直接获取blob数据
    const blob = await response.blob();
    
    // 更新正在导出的文件名
    exportingFileName.value = '投标文件.docx';
    
    // 等待进度条到达90%
  //  await progressPromise;
    
    // 导出成功，将进度条设置为100%
    progressPercent.value = 100;
    
    // 短暂延迟，让用户看到100%的状态
    await new Promise(resolve => setTimeout(resolve, 100));
    
    // 下载文件
    downloadFile(blob, exportingFileName.value, blob.type);
    ElMessage.success('文件导出成功');
  } catch (error) {
    // 忽略取消请求的错误
    if (error instanceof Error && error.name === 'AbortError') {
      return;
    }
    
    console.error('导出失败', error);
    ElMessage.error(`导出失败：${error instanceof Error ? error.message : String(error)}`);
  } finally {
    // 清除状态
    isExporting.value = false;
    abortController.value = null;
    
    // 清除进度条定时器
    if (progressInterval.value) {
      clearInterval(progressInterval.value);
      progressInterval.value = null;
    }
    
    dialogVisiable.value = false;
    close()
  }
}
function downloadFile(
  data: string | Blob,
  filename: string,
  mimeType: string
): void {
  // 转换数据为 Blob
  const blob = data instanceof Blob ? data : new Blob([data], { type: mimeType });

  // 创建下载链接
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;

  // 触发下载
  document.body.appendChild(link);
  link.click();

  // 清理资源
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

// 页面设置数据
const page = reactive({
  size: 'A4',
  direction: 'portrait',
  margin: {
    top: 3.2,
    bottom: 2.5,
    left: 3,
    right: 3,
  },
});
const dialogVisiable = ref(false);
function closeDialog() {
	// 如果正在导出，取消导出操作
	if (isExporting.value) {
		cancelExport();
	} else {
		dialogVisiable.value = false;
	}
}
</script>

<style scoped lang="scss">
:deep(.el-select) {
  width: 90px;
}
:deep(.el-button--warning){
  background: #71B0F9!important;
  color: #000000 !important;
}
:deep(.my-custom-dialog .el-dialog__body){
  padding: 0 20px 20px 20px!important;
}
.dc_dialog{
  flex-flow: column;
  gap:10px;
  align-items: center;
  color:#969696;
}
.template-img {
  cursor: pointer;
}

.config-container {
  width: 100%;
  margin: 0 auto;
  padding: 20px 40px;
  border: 1px solid #eee;
}

.template-section {
  margin-bottom: 20px;
}

.template-list {
  display: flex;
  gap: 10px;
}

.selected-template {
  // background-color: #e6f7ff !important;
  // border-color: #91d5ff !important;
  border: 2px solid #71B0F9;
}
:deep(.el-checkbox-button__inner) {
  /* 保留空规则，避免语法报错 */
  border-left-color:#dcdfe6!important;
}
:deep(.el-checkbox-button.is-checked .el-checkbox-button__inner){
  background-color: #71B0F9!important;
  border-color: #71B0F9!important;
  border-left-color:#dcdfe6!important;
}
:deep(.el-switch.is-checked .el-switch__core){
  background-color: #71B0F9!important;
  border-color: #71B0F9!important;
}
:deep(.el-input-number.is-controls-right .el-input-number__decrease), :deep(.el-input-number.is-controls-right .el-input-number__increase){
  background-color: #bccbf670!important;
}
:deep(.el-input-number__increase){
 background-color: #bccbf670!important;
}
.format-section {
  margin-bottom: 20px;
}

.format-item {
  display: flex;
  align-items: center;
  margin-bottom: 10px;
  gap: 10px;
}

.item-label {
  width: 80px;
  flex-shrink: 0;
}

.page-section {
  margin-bottom: 20px;
}

.page-item {
  display: flex;
  align-items: center;
  margin-bottom: 10px;
  gap: 10px;
}

.button-section {
  display: flex;
  justify-content: center;
  gap: 10px;
}
</style>