<template>
  <div style="display: inline-block;width: 100%;">
      <div v-loading="loading" style="width: 100%;">
        <el-upload
            ref="uploadRef"
            :limit="10"
            multiple
            :auto-upload="false"
             v-model:file-list="fileList"
            accept=".doc,.docx,.pdf"
            :headers="props.upload.headers"
            :action="props.upload.url"
            :on-progress="handleFileUploadProgress"
            :on-success="handleFileSuccess"
            :on-error="handleFileError"
            :on-exceed="handleExceed"
            :before-remove="beforeRemove"
            :before-upload="beforeUpload"
            :on-remove="handleRemove"
            drag
            :disabled="disabled"
            @dragover.prevent
            @drop.prevent
        >
        <div class="el-upload-dragger1">
            <el-icon style="color: #409eff; font-size: 40px;" class="el-icon--upload"><upload-filled /></el-icon>
            <div class="el-upload__text" style="color: #409eff;">点击上传或将文件拖放到此处</div>
            <div class="el-upload__text">
             支持 DOC、DOCX、PDF 格式，单个文件不超过 200MB，最多 10 个文件
            </div>
          </div>
        </el-upload>
      </div>
  </div>
</template>

<script lang="ts" setup name="importExcel">
import { request, downloadFile } from '/@/utils/service';
import {inject,ref,watch} from "vue";
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import {  ElMessage ,UploadUserFile} from 'element-plus'
import type { Action } from 'element-plus'
import icon from '/@/assets/img/documentSet/upload.png'
import { documentInfo } from '/@/stores/documentSetInfo'
import { DelObjFile } from '/@/views/system/documentSet/api'
const documentInfoStore = documentInfo()
//upload.png
// const refreshView = inject('refreshView')
const emit = defineEmits(['filesChange', 'uploadComplete', 'uploadError', 'selectionChange']);
let props = defineProps({
  upload: {
    type: Object,
    default () {
      return {
        // 是否显示弹出层
        open: true,
        // 弹出层标题
        title: '',
        // 是否禁用上传
        isUploading: false,
        // 是否更新已经存在的用户数据
        updateSupport: 0,
        // 设置上传的请求头部
        headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
        url: getBaseURL() + 'api/system/file/'
      }
    }
  },
  isError:{
    type:Boolean
  },
  api: { // 导入接口地址
    type: String,
    default () {
      return undefined
    }
  }
})
const disabled = ref(false)
let loading = ref(false)
const uploadRef = ref()
const uploadShow = ref(false)
const isUploading = ref(false)
const uploadProgress = ref(0)

// 已上传成功的文件列表（用于父组件触发解析）
interface UploadedFile { id: number; name: string; size: number }
const uploadedFiles = ref<UploadedFile[]>([])
// 已上传失败文件名列表
const failedFiles = ref<string[]>([])
// 本次提交上传的总文件数（用于判断是否全部完成）
const pendingCount = ref(0)

/** 导入按钮操作 */

/** 下载模板操作 */
const importTemplate=function () {
  downloadFile({
    url: props.api + 'import_data/',
    params: {},
    method: 'get'
  })
}
/***
 * 批量更新模板
 */
const updateTemplate=function () {
  downloadFile({
    url: props.api + 'update_template/',
    params: {},
    method: 'get'
  })
}
// 删除前确认：同步调用 DelObjFile 删除服务端文件
const beforeRemove = function(file: UploadUserFile){
  // 已上传成功的文件才需要调服务端删除
  const uploaded = uploadedFiles.value.find(f => f.name === file.name)
  if (uploaded) {
    DelObjFile(uploaded.id).then((res)=>{
      if(res.code!==2000){
        ElMessage({
          type: 'error',
          message: res.msg,
        })
      }
    })
  }
  return true
}
// 文件上传中处理
const handleFileUploadProgress=function (event:any, file:any, fileList:any) {
  isUploading.value = true
  // 计算上传进度百分比
  uploadProgress.value = Math.floor((event.percent || 0) * 100)
}
// 文件上传成功处理（每文件一次）
const handleFileSuccess=function (response:any, file:any, fileListParam:any) {
  if(response.code==2000){
    uploadedFiles.value.push({
      id: response.data.id,
      name: file.name,
      size: file.size,
    })
    // 兼容旧逻辑：store.file_id 指向第一个文件
    if (uploadedFiles.value.length === 1) {
      documentInfoStore.file_id = response.data.id
    }
    // 同步 file_ids 到 store
    documentInfoStore.file_ids = uploadedFiles.value.map(f => f.id)
    ElMessage({
      type: 'success',
      message: `${file.name} 上传成功`,
    })
  } else {
    failedFiles.value.push(file.name)
    ElMessage({
      type: 'error',
      message: `${file.name}: ${response.msg}`,
    })
  }
  batchFinishedCount++
  // 通知父组件已上传文件列表变化
  emit('filesChange', [...uploadedFiles.value])
  // 检查是否全部上传完成
  checkAllUploaded(fileListParam)
}
// 文件上传失败处理（网络错误等）
const handleFileError = function(error: Error, file: any, fileListParam: any) {
  failedFiles.value.push(file.name)
  batchFinishedCount++
  ElMessage({
    type: 'error',
    message: `${file.name} 上传失败: ${error?.message || '网络错误'}`,
  })
  checkAllUploaded(fileListParam)
}
// 本次提交批次中已终结（success/fail）的文件计数
let batchFinishedCount = 0

// 检查本次提交是否全部上传完成：用独立计数器，不依赖 el-upload 内部 fileList 状态
const checkAllUploaded = function(_fileListParam: UploadUserFile[]) {
  if (batchFinishedCount < pendingCount.value) return
  isUploading.value = false
  if (uploadedFiles.value.length > 0) {
    emit('uploadComplete', [...uploadedFiles.value])
  } else {
    // 全部失败
    emit('uploadError', [...failedFiles.value])
  }
}
// 父组件手动触发上传
const submit = function() {
  if (fileList.value.length === 0) {
    ElMessage({ type: 'warning', message: '请先选择文件' })
    return
  }
  isUploading.value = true
  uploadedFiles.value = []
  failedFiles.value = []
  batchFinishedCount = 0
  pendingCount.value = fileList.value.length
  uploadRef.value?.submit()
}
// 清空已选文件列表（供父组件调用）
const clearFiles = function() {
  fileList.value = []
  uploadedFiles.value = []
  failedFiles.value = []
  uploadRef.value?.clearFiles?.()
}
defineExpose({ submit, clearFiles, uploadedFiles })
let fileList = ref<UploadUserFile[]>([])

// limit 已满时触发：提示用户最多文件数
const handleExceed = function() {
  ElMessage({
    type: 'warning',
    message: '最多上传 10 个文件',
  })
}

// 文件上传前验证
const beforeUpload = function(file: File) {
  // 定义允许的文件类型
  const allowedTypes = ['.doc', '.docx', '.pdf'];
  // 获取文件扩展名
  const fileExtension = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
  // 检查文件类型
  if (!allowedTypes.includes(fileExtension)) {
    ElMessage({
      type: 'error',
      message: `${file.name} 类型不支持，请上传 DOC、DOCX 或 PDF 格式`,
    });
    return false;
  }
  // 检查文件大小，200MB = 200 * 1024 * 1024 字节
  const maxSize = 200 * 1024 * 1024;
  if (file.size > maxSize) {
    ElMessage({
      type: 'error',
      message: `${file.name} 超出限制，单个文件不超过200MB`,
    });
    return false;
  }
  return true;
}

// 文件从列表移除后处理：同步从 uploadedFiles 移除，并复位上传状态以便重新上传
const handleRemove = function(file: UploadUserFile, fileListParam: UploadUserFile[]) {
  // 从已上传列表中移除（如果存在）
  const idx = uploadedFiles.value.findIndex(f => f.name === file.name)
  if (idx >= 0) {
    uploadedFiles.value.splice(idx, 1)
    documentInfoStore.file_ids = uploadedFiles.value.map(f => f.id)
    // 兼容旧逻辑：更新 file_id 指向第一个或清空
    documentInfoStore.file_id = uploadedFiles.value[0]?.id?.toString() || ''
  }
  // 移除后复位上传状态，避免残留的 isUploading 导致提交按钮卡死
  isUploading.value = false
  batchFinishedCount = 0
  pendingCount.value = 0
  // 通知父组件
  emit('filesChange', [...uploadedFiles.value])
}
watch(
	() => props.isError,
	(val) => {
		if(val){
      // 错误状态复位：允许用户重新选择/上传，但不清空已选文件列表
      disabled.value = false
      isUploading.value = false
    }
	},
	{
		deep: true,
	}
);

// 监听 fileList 变化，通知父组件当前已选文件数（含未上传的）
// auto-upload=false 模式下，用户选择文件后 fileList 立即更新，
// 但 uploadedFiles 要等上传成功才有数据，父组件需要通过此事件感知"有文件被选中"以启用提交按钮
watch(
  fileList,
  (newFileList) => {
    emit('selectionChange', newFileList.length)
  },
  { deep: true }
);


</script>

<style scoped lang="scss">
:deep(.el-upload){
  width: 100%;
}
.el-upload-dragger1{
  padding:10px;
  width: 100%;
  //border: 1px dashed var(--el-border-color);
  // min-height: 180px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.onebtn{
  cursor: pointer;
  padding: 5px 30px;
  background: #fff;
  // border: 2px solid ##FF8807;
  border-radius: 5px;
  font-size: 14px;
  font-weight: 600px;
  color: #FF8807 !important;
}
.onebtn:hover {
  transform: translateY(-1px);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.15);
}
.flex{
    display: flex;
    flex-flow: column;
    justify-content: center;
    width: 450px;
}
.uploadcantian{
    padding: 0 10px;
    height: 12vh;
    width: 100%;
    //background: url('/@/assets/img/documentSet/image.png') no-repeat center;
    background-size: 100% 100%;
    align-items: center;
}


.file-lists{
    width: 380px;
    position: relative;
    .item{
        align-items: center;
        gap: 20px;
    }
    .file-img{
        width: 40px;
        height: 40px;
    }
}
.stutas{
    position: absolute;
    right: 20px;
    top: 0px;
    align-items: center;
    
}
.progress-container {
    position: absolute;
    right: 20px;
    top: 50%;
    transform: translateY(-50%);
}
</style>
