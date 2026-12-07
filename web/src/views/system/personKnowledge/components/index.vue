<template>
  <fs-page style="padding: 20px;">
    <div class="flex" style="margin-bottom: 10px;">
      <div @click="goTo" class="flex title">
        <el-icon><Back /></el-icon>
        <div>返回知识库 &nbsp;|</div>
       </div>
      <div class="mune"> {{ router.currentRoute.value.query.name }}</div>
    </div>
    <div style="width: 95%; margin: 0 auto;">
        <el-upload
          class="upload-demo"
          drag
          v-if="auth('per-documents:Create')"
          :accept="accept"
          :data="{'kb': router.currentRoute.value.query.id}"
          v-model:file-list="file"
          :headers="upload.headers"
          :action="upload.url"
          :disabled="isUploading"
          :limit="1"
          ref="uploadRef"
          :before-upload="handleBeforeUpload"
          :on-progress="handleFileUploadProgress"
          :on-success="handleFileSuccess"
          :on-error="handleFileError"
          multiple
        >
          <el-icon style="color: #409eff;" class="el-icon--upload"><upload-filled /></el-icon>
          <div class="el-upload__text" style="color: #409eff;">点击上传或将文件拖放到此处</div>
          <div class="el-upload__text">
              单份文件大小上限100MB，支持文件类型：pdf、docx、doc、xlsx
          </div>
          <!-- <template #file="{ file }">
            <div></div>
          </template> -->
        </el-upload>
    </div>
    <fs-crud ref="crudRef" v-bind="crudBinding">
      <template #cell-rowHandle-right="scope">
        <el-button v-auth="'per-documents:Delete'" type="danger" link size="mini" @click="handleDelete(scope)">删除</el-button>
      </template>
    </fs-crud>
  </fs-page>
</template>

<script lang="ts" setup>
import { ref, onMounted, onUnmounted, watch } from 'vue';
import { useExpose, useCrud } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import { useRouter } from 'vue-router'
import { Session } from '/@/utils/storage';
import { getBaseURL } from '/@/utils/baseUrl';
import { ElMessageBox, ElMessage, UploadUserFile } from 'element-plus'
import { Back } from '@element-plus/icons-vue'
import { auth } from '/@/utils/authFunction';
import { DelObj } from './api';
import { useLoginModal } from '/@/stores/loginModal';
import { useUserInfo } from '/@/stores/userInfo';
import { storeToRefs } from 'pinia';

const router = useRouter()
const loginModal = useLoginModal();
const { userInfos } = storeToRefs(useUserInfo());
const uploadRef = ref(null);

const isUploading = ref(false);
const accept = '.pdf, .docx, .doc, .xlsx';
const upload = {
  headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
  url: getBaseURL() + `api/knowledge/documents/`
}
const file = ref<UploadUserFile[]>([])

const handleBeforeUpload = (file: File) => {
  // 匿名上传需登录：点上传内容才提示登录（el-upload 走原生 XHR，不走 axios 拦截器，须在此门控）
  if (!loginModal.requireLogin()) return false;
  // 定义允许的文件类型
  const allowedTypes = ['.pdf', '.docx', '.doc', '.xlsx'];
  // 获取文件扩展名
  const fileExtension = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
  // 检查文件类型
  if (!allowedTypes.includes(fileExtension)) {
    ElMessage({
      type: 'error',
      message: '文件类型不支持，请上传pdf、docx、doc、xlsx格式的文件'
    });
    return false;
  }
  // 检查文件大小（100MB）
  const maxSize = 100 * 1024 * 1024;
  if (file.size > maxSize) {
    ElMessage({
      type: 'error',
      message: '文件大小超过限制，单份文件大小上限100MB'
    });
    return false;
  }
  return true;
};

const handleFileUploadProgress=function (event:any, file:any, fileList:any) {
  isUploading.value = true
}
const handleFileSuccess=function (response:any, file:any, fileList:any) {
  isUploading.value = false
  file.value = []
  uploadRef.value.clearFiles()
  // el-upload 使用原生 XHR，不走 axios 拦截器，需自行根据业务码提示
  if (response && response.code && response.code !== 2000) {
    ElMessage({ type: 'error', message: response.msg || '上传失败' })
    return
  }
  ElMessage({ type: 'success', message: response?.msg || '上传成功' })
  crudExpose.doRefresh();
  // 上传成功后启动轮询，实时刷新解析进度
  startPolling();
}
// HTTP 层失败（断网/5xx 等）不会走 on-success，必须在此复位上传标志，否则上传区永久禁用
const handleFileError = function () {
  isUploading.value = false
  uploadRef.value?.clearFiles()
  ElMessage({ type: 'error', message: '上传失败，请重试' })
}
const handleDelete = async (scope: any) => {
  ElMessageBox.confirm(
    '您确定要删除该记录吗？',
    '删除确认',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning'
    }
  ).then(async () => {
    try {
      const res = await DelObj(router.currentRoute.value.query.id,scope.row.id);
      if (res.code == 2000) {
        // 删除成功后，重新从后端获取数据
        crudExpose.doRefresh();
        ElMessage({
          type: 'success',
          message: '删除成功'
        });
      }
    } catch (error) {
      ElMessage({
        type: 'error',
        message: '删除失败，请重试'
      });
    }
  }).catch(() => {
    // 用户取消删除
  });
};
// ==================== 解析进度轮询 ====================
let pollTimer: any = null;
let pollCount = 0;
const POLL_INTERVAL = 3000;
const POLL_MAX_TICKS = 200; // 约10分钟上限，防止无限轮询

// 终态：成功/失败/超时/错误
const isFinalStatus = (row: any): boolean => {
  const s = row?.parse_status || '';
  return s === '解析成功' || s.includes('失败') || s.includes('超时') || s.includes('错误');
};

const stopPolling = () => {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
};

const startPolling = () => {
  if (pollTimer) return;
  pollCount = 0;
  pollTimer = setInterval(async () => {
    pollCount++;
    try {
      await crudExpose.doRefresh();
      const data: any[] = crudExpose.crudBinding.value.data ?? [];
      if (data.length > 0 && data.every(isFinalStatus)) {
        stopPolling();
        return;
      }
    } catch (e) {
      console.error('轮询解析进度失败:', e);
    }
    if (pollCount >= POLL_MAX_TICKS) stopPolling();
  }, POLL_INTERVAL);
};

// crud组件的ref
const crudRef = ref();
// crud 配置的ref
const crudBinding = ref();
// 暴露的方法
const { crudExpose } = useExpose({ crudRef, crudBinding });
// 你的crud配置
const { crudOptions } = createCrudOptions({ crudExpose }, { startPolling, stopPolling });
// 初始化crud配置
const { resetCrudOptions } = useCrud({ crudExpose, crudOptions });
const goTo = function(){
  router.push({
    path: '/personKnowledge',
    // query: { id: res.name } // 会拼接为 ?title=vue3&type=guide
  })
}
// 页面打开后获取列表数据
onMounted(() => {
  // 匿名浏览不自动拉列表（避免 401 自动弹登录）
  if (Session.get('token')) crudExpose.doRefresh();
});
// 弹窗登录后组件复用不重新挂载，监听登录态变化主动刷新列表
watch(() => userInfos.value.username, (val) => {
  if (val) crudExpose.doRefresh();
});
// 页面销毁时停止轮询
onUnmounted(() => {
  stopPolling();
});
</script>
<style lang="scss">
// 全局样式，不使用scoped确保能应用到子组件
.status-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
}
.status-success {
  background-color: #f0f9eb;
  color: #67c23a;
  border: 1px solid #e1f3d8;
}
.status-fail {
  background-color: #fef0f0;
  color: #f56c6c;
  border: 1px solid #fde2e2;
}
.status-processing {
  background-color: #fdf6ec;
  color: #e6a23c;
  border: 1px solid #f5dab1;
}
.status-pending {
  background-color: #f4f4f5;
  color: #909399;
  border: 1px solid #e9e9eb;
}
</style>

<style scoped lang="scss">
.head{

}
.flex{
  display: flex;
  align-items: center;
}
.title{
  cursor: pointer;
  color: #858c99;
  font-family: PingFangSC, PingFang SC;
  font-size: 18px;
  font-weight: 400;
  height: 24px;
  line-height: 24px;
  margin-left: 4px;
}
.mune{
  margin-left: 5px;
  color: #333;
  font-family: PingFangSC, PingFang SC;
  font-size: 18px;
  font-weight: 500;
  height: 32px;
  line-height: 32px;
}
</style>