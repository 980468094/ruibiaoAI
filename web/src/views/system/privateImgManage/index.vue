<template>
  <fs-page>
    <el-row class="menu-el-row">
      <!-- 左侧菜单树 -->
      <el-col :span="5">
        <div class="menu-box menu-left-box">
          <MenuTreeCom
            ref="menuTreeRef"
            v-model="menuId"
            :num="num"
            @treeClick="handleTreeClick"
            @updateDept="handleUpdateMenu"
            @deleteDept="handleDeleteMenu"
          />
        </div>
      </el-col>
			
      <!-- 右侧主要内容区域 -->
        <el-col :span="19">
          <!-- 搜索和上传区域 -->
          <div v-if="menuId !== 0" class="action-bar">
            <!-- 上传组件 -->
          
          </div>

          <!-- 工具行：搜索框靠左 + 上传入口靠右（不占用图片网格格子，避免最后一行孤图） -->
          <div class="toolbar-row">
            <div class="toolbar-search">
              <el-input
                v-if="auth('images:Search')"
                v-model="searchParams.keyword"
                placeholder="搜索图片名称"
                clearable
                @input="handleSearchInput"
                @clear="handleSearchClear"
                @keyup.enter="handleSearch"
                :disabled="isLoading || menuId === 0"
              >
                <template #prefix>
                  <el-icon><Search /></el-icon>
                </template>
              </el-input>
              <el-button
                v-if="auth('images:Search')"
                class="toolbar-search-btn"
                type="primary"
                @click="handleSearch"
                :loading="isLoading"
              >
                <el-icon v-if="!isLoading"><Search /></el-icon>
                搜索
              </el-button>
            </div>

            <el-upload
              v-if="auth('images:Create') && menuId !== 0"
              class="toolbar-upload"
              v-model:file-list="fileLists"
              accept=".jpg,.jpeg,.png"
              :headers="props.upload.headers"
              :action="props.upload.url"
              :on-progress="handleFileUploadProgress"
              :on-success="handleFileSuccess"
              :before-upload="beforeUpload"
              :show-file-list="false"
              multiple
            >
              <el-button type="primary" :loading="isUploading" :disabled="isLoading">
                <el-icon><upload-filled /></el-icon>
                上传图片
              </el-button>
            </el-upload>
          </div>

          <!-- 搜索结果提示 -->
          <div v-if="searchParams.keyword && displayedImages.length > 0" class="search-result-tip">
            搜索"{{ searchParams.keyword }}" 共找到 {{ totalImages }} 个结果
            <el-button type="text" @click="handleClearSearch" class="clear-search-btn">
              清除搜索
            </el-button>
          </div>

          <!-- 加载状态 -->
          <div v-if="isLoading" class="loading-state">
            <el-icon size="48" class="loading-icon"><Loading /></el-icon>
            <p class="loading-text">加载中...</p>
          </div>

          <!-- 空状态提示 -->
          <div v-if="!isLoading && displayedImages.length === 0" class="empty-state">
            <div class="empty-content-wrapper">
              <!-- 左侧：上传组件 -->
              <div class="empty-left-section">
                <div class="upload-container" v-if="auth('images:Create') &&menuId!==0">
                  <div class="upload-item">
                    <el-upload
                      class="upload-beautified"
                      drag
                      v-model:file-list="fileLists"
                      accept=".jpg,.jpeg,.png"
                      
                      :headers="props.upload.headers"
                      :action="props.upload.url"
                      :on-progress="handleFileUploadProgress"
                      :on-success="handleFileSuccess"
                      :before-upload="beforeUpload"
                      :show-file-list="false"
                      multiple
                    >
                      <div class="upload-content">
                        <div class="upload-icon">
                          <el-icon><upload-filled /></el-icon>
                        </div>
                        <div class="upload-text">
                          <div class="upload-title">点击或拖拽上传</div>
                          <div class="upload-subtitle">支持 JPG、PNG 格式</div>
                          <div class="upload-hint">单张不超过 5MB</div>
                        </div>
                        <div class="upload-button">
                          <el-button type="primary" size="small" round>
                            选择文件
                          </el-button>
                        </div>
                      </div>
                    </el-upload>
                  </div>
                </div>
              </div>
              
              <!-- 右侧：提示信息 -->
              <div class="empty-right-section">
                <div class="empty-icon">
                  <el-icon size="64"><Picture /></el-icon>
                </div>
                <div class="empty-text">
                  <template v-if="searchParams.keyword">
                    <p>未找到包含"{{ searchParams.keyword }}"的图片</p>
                    <el-button type="primary" @click="handleClearSearch">查看全部图片</el-button>
                  </template>
                  <template v-else-if="menuId === 0">
                    <p>请先选择左侧的图片分类</p>
                  </template>
                  <template v-else>
                    <p>该分类下暂无图片</p>
                  </template>
                </div>
              </div>
            </div>
          </div>

          <!-- 图片网格列表 - 每行 5 个 -->
          <div class="image-grid" v-if="!isLoading && displayedImages.length > 0">
            
            <transition-group name="image-item" tag="div" class="image-list">
              <div
                @click="imgChoose(item, index)"
                :class="`item-img ${isImageSelected(item.id) ? 'ischeck' : ''}`"
                v-for="(item, index) in displayedImages"
                :key="item.id || index"
              >

                <div class="image-container">
                  <img :src="getBaseURL(item.image, true)" class="image-content" loading="lazy" decoding="async" />
                </div>
                <div class="image-title ellipsis">{{ item.title || '未命名' }}</div>
                <div class="check-indicator" v-if="isImageSelected(item.id)">
                  <el-icon><check /></el-icon>
                </div>
              </div>

            </transition-group>
              <div style="margin-top:20px;" v-if="!isLoading && totalImages > 0">
            <el-pagination
              v-model:current-page="pagination.currentPage"
              v-model:page-size="pagination.pageSize"
              :page-sizes="[10, 15, 20, 30, 50]"
              :small="false"
              :background="true"
              layout="total, sizes, prev, pager, next, jumper"
              :total="totalImages"
              @size-change="handlePageSizeChange"
              @current-change="handlePageChange"
            />
          </div>
          </div>
          <!-- 自定义进度显示 - 移出到el-upload外部 -->
          <div class="custom-upload-item" v-if="isUploading && currentUploadFile">
            <div class="upload-item-header">
                <div class="upload-item-name ellipsis">{{ truncateText(currentUploadFile.name, 15) }}</div>
              </div>
            <div class="upload-progress-container">
              <el-progress 
                :percentage="animatedProgress"
                :status="animatedProgress === 100 ? 'success' : undefined"
                stroke-width="6"
                class="upload-progress"
              />
              <span class="upload-percentage" :style="{ opacity: currentUploadFile.percentage > 0 ? 1 : 0 }">
                {{ animatedProgress }}%
              </span>
            </div>
          </div>
          <!-- 分页组件 -->
        
        </el-col>
     

      <!-- 图片详情抽屉 -->
      <el-drawer v-model="drawer" :direction="direction" :size="600" resizable>
        <div class="detail-panel">
          <div class="detail-header">
            <img :src="getBaseURL(imgDeetail.image, true)" class="detail-image"  @click="previewImage(imgDeetail)"/>
            
          </div>

          <div class="detail-content">
            <!-- 加载状态 -->
            <div v-if="isLoadingDetail" class="loading-detail-state">
              <el-icon size="48" class="loading-icon"><Loading /></el-icon>
              <p class="loading-text">加载中...</p>
            </div>
            
            <!-- 实际内容 -->
            <template v-else-if="imgDeetail.id">
              <div class="form-section">
                <div class="detail-input-group">
                  <label class="input-label">标题</label>
                  <el-input v-model="imgDeetail.title" placeholder="请输入图片标题" />
                </div>
              </div>

              <div class="form-section">
                <div class="detail-input-group">
                  <label class="input-label">关键词描述</label>
                  <el-input
                    :autosize="{ minRows: 6, maxRows: 8 }"
                    type="textarea"
                    v-model="imgDeetail.description"
                    placeholder="添加更多描述可更有效被检索，用英文逗号隔开"
                    @input="handleDescriptionInput"
                  />
                  <div class="char-count">{{ imgDeetail.description ? imgDeetail.description.length : 0 }}</div>
                </div>
              </div>

              <div class="form-section">
                <label class="input-label">识别状态</label>
                <el-tag :type="parseStatusType" effect="light">{{ parseStatusText }}</el-tag>
              </div>
            </template>
            
            <!-- 内容已清空状态 -->
            <div v-else class="empty-detail-state">
              <p>内容已清空，请选择其他图片查看详情</p>
            </div>
          </div>

          <div class="detail-actions">
            <el-button type="primary" @click="update" :loading="isUpdating"  v-if="auth('images:Update')">
              <el-icon><Check /></el-icon>
              保存
            </el-button>
            <el-button type="danger" @click="handleDeleteImage" :loading="isDeleting" v-if="auth('images:Delete')">
              <el-icon><Close /></el-icon>
              删除
            </el-button>
          </div>
        </div>
      </el-drawer>

      <!-- 图片预览组件 -->
      <FilePreview 
				v-model="previewDialogVisible"
        :file-data="currentPreviewFile" 
        :title="previewTitle"
        @close="handlePreviewClose"
      />
    </el-row>
  </fs-page>
</template>

<script lang="ts" setup name="gallery/galleries">
import { ref, watch, nextTick, computed } from 'vue';
import MenuTreeCom from './MenuTreeCom/index.vue';
import FilePreview from '/@/components/FilePreview/index.vue';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { DelObjImg, GetListImg, GetObj, UpdateObjImg, addImg } from './api';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Check, UploadFilled, Loading, Close, Search, Picture } from '@element-plus/icons-vue';
import type { DrawerProps } from 'element-plus'
import {auth} from '/@/utils/authFunction'
import { useLoginModal } from '/@/stores/loginModal'
const loginModal = useLoginModal()
// 基础URL
const baseURL = import.meta.env.VITE_API_URL;

// 菜单相关
const menuId = ref(0);
const num = ref(0);
const menuTreeRef = ref<any>(null);

// 上传相关
const isVisible = ref(false);
const isUploading = ref(false);
const fileLists = ref<any[]>([]);

// 搜索相关
const searchParams = ref({
  keyword: '',
  debounceTimer: null as NodeJS.Timeout | null
});

// 分页相关
const pagination = ref({
  currentPage: 1,
  pageSize: 15,
});

// 图片数据相关
interface img {
  id: number,
  name: string,
  image: string,
  status?: Boolean,
  isCheck: boolean,
  title?: string,
  file_list?: object,
  description?: string | any[],
  parse_status?: string
}

// 当前页的图片数据（不再一次性拉全量）
const allImages = ref<img[]>([]);
// 后端返回的总条数，用于分页组件渲染
const totalImages = ref(0);
// 跨页保持选中的图片 ID 集合（替代原来每项上的 isCheck 字段）
const selectedImageIds = ref<Set<number>>(new Set());
const imgDeetail = ref<img>({});
const isLoading = ref(false);
const isUpdating = ref(false);
const isDeleting = ref(false);
const isLoadingDetail = ref(false); // 图片详情加载状态
const lastSelectedImageId = ref<number | null>(null); // 上一次选中的图片ID

// 请求取消控制器：切图库 / 翻页 / 搜索时取消上一次未完成的请求
let currentAbortController: AbortController | null = null;
// 请求版本号：作为 signal 不可用时的兜底（响应回来时比对自己发出的版本号）
let requestVersion = 0;

// 图片预览相关
const previewDialogVisible = ref(false);
const currentPreviewFile = ref({});
const previewTitle = ref('');

// 预览图片
const previewImage = (item: img) => {
  // 使用标准的getBaseURL函数处理图片URL
  currentPreviewFile.value = {
    url: getBaseURL(item.image, true),
    name: '图片预览'
  };
  previewTitle.value = '图片预览';
  previewDialogVisible.value = true;
};

// 关闭预览
const handlePreviewClose = () => {
  previewDialogVisible.value = false;
};

// 抽屉相关
const direction = ref<DrawerProps['direction']>();
const drawer = ref(false);

// 当前页显示的图片（后端已按页返回，无需前端再切片）
const displayedImages = computed(() => {
  return allImages.value;
});

// 是否已选中某图片（跨页保持）
const isImageSelected = (id: number) => selectedImageIds.value.has(id);

// Props定义
const props = defineProps({
  upload: {
    type: Object,
    default () {
      return {
        headers: { Authorization: 'JWT ' + Session.get('token') },
        url: getBaseURL() + 'api/system/file/'
      }
    }
  },
  api: {
    type: String,
    default () {
      return undefined
    }
  }
});

// 监听分页参数变化 → 重新拉取当前页（后端分页）
watch(
  () => [pagination.value.currentPage, pagination.value.pageSize],
  () => {
    if (menuId.value !== 0) {
      loadCurrentPageImages();
    }
  }
);

// 监听抽屉关闭事件，清空详情数据
watch(drawer, (newVal, oldVal) => {
  // 当抽屉从打开状态变为关闭状态时清空数据
  if (oldVal === true && newVal === false) {
    imgDeetail.value = {};
    isLoadingDetail.value = false;
    lastSelectedImageId.value = null;
  }
});

// 监听菜单ID变化 → 重置搜索和分页，拉取第一页
watch(menuId, (newVal) => {
  if (newVal !== 0) {
    resetSearchAndPagination();
    loadCurrentPageImages();
  } else {
    clearImageData();
  }
});

// 处理描述，只允许英文逗号
const handleDescriptionInput = () => {
  if (imgDeetail.value.description) {
    imgDeetail.value.description = imgDeetail.value.description.replace(/，/g, ',');
  }
};

// 菜单点击
const handleTreeClick = async (record: Number) => {
  menuId.value = record;
};

// 识别状态文案映射
const parseStatusText = computed(() => {
  const map: Record<string, string> = {
    '待解析': '待解析',
    '处理中': '识别中...',
    '解析成功': '识别成功',
    '解析失败': '识别失败',
    '处理超时': '识别超时',
  };
  const status = imgDeetail.value.parse_status;
  return map[status] || status || '未知';
});

// 识别状态颜色映射：成功绿色、失败红色、处理中橙色、其他灰色
const parseStatusType = computed(() => {
  const map: Record<string, 'success' | 'danger' | 'warning' | 'info'> = {
    '待解析': 'info',
    '处理中': 'warning',
    '解析成功': 'success',
    '解析失败': 'danger',
    '处理超时': 'warning',
  };
  return map[imgDeetail.value.parse_status] || 'info';
});

// 加载当前页的图片数据（按需分页，不再一次性拉全量）
const loadCurrentPageImages = async () => {
  if (menuId.value === 0) return;

  // 取消上一次未完成的请求（避免竞态：后发先至覆盖）
  if (currentAbortController) {
    currentAbortController.abort();
  }
  const abortController = new AbortController();
  currentAbortController = abortController;
  // 版本号兜底：即使 signal 未被透传，也能识别过期响应
  const myVersion = ++requestVersion;

  isLoading.value = true;

  try {
    const keyword = searchParams.value.keyword.trim();
    const params: any = {
      gallery: menuId.value,
      page: pagination.value.currentPage,
      limit: pagination.value.pageSize,
    };
    if (keyword) params.keyword = keyword;

    const response = await GetListImg(params, { signal: abortController.signal });

    // 版本号兜底：过期响应直接丢弃
    if (myVersion !== requestVersion) return;
    // 主动取消的请求静默退出（request.ts 已拦截 cancel 错误，这里是双保险）
    if (abortController.signal.aborted) return;

    if (response.code !== 2000) {
      ElMessage({ type: 'error', message: response.msg || '获取图片列表失败' });
      clearImageData();
      return;
    }

    const pageData: img[] = (response.data || []).map((item: any) => ({
      ...item,
      // 兼容后端精简序列化（image_url）与旧格式（file_list.url / file_list.file_url）
      image: item.image_url
        ? item.image_url
        : (item.file_list?.url ? item.file_list.url : item.file_list?.file_url),
    }));
    allImages.value = pageData;
    totalImages.value = Number(response.total) || 0;
  } catch (error: any) {
    // 取消的请求不报错、不弹提示
    if (error?.code === 'ERR_CANCELED' || error?.name === 'CanceledError' || abortController.signal.aborted) {
      return;
    }
    console.error('加载图片列表失败:', error);
    ElMessage({ type: 'error', message: '加载图片列表时发生错误' });
    clearImageData();
  } finally {
    // 只有当前请求是自己时才重置 loading（避免后一个请求被前一个 finally 误关闭 loading）
    if (currentAbortController === abortController) {
      isLoading.value = false;
      currentAbortController = null;
    }
  }
};

// 清除图片数据
const clearImageData = () => {
  allImages.value = [];
  totalImages.value = 0;
  imgDeetail.value = {};
};

// 重置搜索和分页
const resetSearchAndPagination = () => {
  searchParams.value.keyword = '';
  pagination.value.currentPage = 1;
};

// 删除菜单/重置
const handleDeleteMenu = (record?: Number) => {
  menuId.value = 0;
  clearImageData();
  fileLists.value = [];
  num.value = 0;
  resetSearchAndPagination();
};

// 文件上传相关
const currentUploadFile = ref<any>(null);
// 新增的动画进度变量，用于显示进度条
const animatedProgress = ref(0);
// 存储动画ID
let progressAnimationId: number | null = null;

// 文件上传前检查
const beforeUpload = (file: File) => {
  // 匿名上传需登录：点上传内容才提示登录（el-upload 走原生 XHR，不走 axios 拦截器，须在此门控）
  if (!loginModal.requireLogin()) return false;
  // 检查文件类型
  const isImage = file.type.startsWith('image/');
  if (!isImage) {
    ElMessage.error('只允许上传图片文件!');
    return false;
  }
  // 检查文件大小
  const isLessThan5M = file.size / 1024 / 1024 < 5;
  if (!isLessThan5M) {
    ElMessage.error('上传图片大小不能超过 5MB!');
    return false;
  }
  return true;
};

// 文本截断函数
const truncateText = (text: string, maxLength: number) => {
  if (!text || text.length <= maxLength) {
    return text;
  }
  return text.substring(0, maxLength) + '...';
};

const handleFileUploadProgress = (event: any, file: any, fileList: any) => { 
  isUploading.value = true;
  // 只跟踪当前正在上传的文件
  currentUploadFile.value = file;
  
  // 使用浏览器提供的实际上传进度百分比，但限制最大为99%
  if (event && event.total > 0) {
    const actualPercent = Math.round((event.loaded / event.total) * 100);
    // 进度条从0到99，接口完成后再到100
    const percent = Math.min(actualPercent, 99);
    
    // 如果已经有动画在运行，先清除它
    if (progressAnimationId) {
      cancelAnimationFrame(progressAnimationId);
      progressAnimationId = null;
    }
    
    // 创建一个平滑过渡到实际进度的动画
    const targetPercentage = percent;
    const currentPercentage = animatedProgress.value;
    const duration = 500; // 动画持续时间
    const startTime = performance.now();
    
    const animateProgress = (currentTime: number) => {
      const elapsedTime = currentTime - startTime;
      const progress = Math.min(elapsedTime / duration, 1);
      
      // 使用缓动函数使动画更自然
      const easeOutQuad = (t: number) => t * (2 - t);
      const easedProgress = easeOutQuad(progress);
      
      // 线性插值计算当前百分比
      animatedProgress.value = Math.round(currentPercentage + (targetPercentage - currentPercentage) * easedProgress);
      
      if (progress < 1) {
        progressAnimationId = requestAnimationFrame(animateProgress);
      }
    };
    
    // 开始动画
    progressAnimationId = requestAnimationFrame(animateProgress);
  } else if (!animatedProgress.value) {
    // 如果无法获取实际进度且进度为0，显示一个默认的加载动画
    animatedProgress.value = 0;
  }
};

const handleFileSuccess = async (response: any, file: any, fileList: any) => {
  // 确保进度显示为100%
  animatedProgress.value = 100;
  // gallery: menuId
  try {
    // 调用 /api/system/file/ 接口
    const fileApiResponse = await addImg({
      gallery: menuId.value,
      file_list: response.data.id,
    });
    ElMessage({ type: 'success', message: '上传图片成功' });
  } catch (error) {
    ElMessage({ type: 'error', message: error.msg || '上传图片失败' });
  }
  
  setTimeout(() => {
    // 清除动画
  if (progressAnimationId) {
    cancelAnimationFrame(progressAnimationId);
    progressAnimationId = null;
  }

  isUploading.value = false;
  currentUploadFile.value = null;
  fileLists.value = fileList;
  // num.value++;

  // 上传成功后：跳到第一页并重新拉取（新图片按 update_datetime 倒序排在最前）
  if (menuId.value !== 0) {
    pagination.value.currentPage = 1;
    loadCurrentPageImages();
  }

  if (menuTreeRef.value?.getlist) {
    menuTreeRef.value.getlist();
  }
  }, 500);
  
};

// 选择图片查看详情
const imgChoose = async (res: img, idx: number) => {
  drawer.value = true;
  isLoadingDetail.value = true;

  try {
    const response = await GetObj(res.id);
    if (response.code === 2000) {
      imgDeetail.value = { ...res, ...response.data };
      // 处理关键词格式
      if (Array.isArray(imgDeetail.value.description) && imgDeetail.value.description[0]?.name !== undefined) {
        imgDeetail.value.description = imgDeetail.value.description.map((i: any) => i.name).join(',');
      } else if (Array.isArray(imgDeetail.value.description)) {
        imgDeetail.value.description = imgDeetail.value.description.join(',');
      }
    } else {
      ElMessage({ type: 'error', message: response.msg || '获取详情失败' });
      imgDeetail.value = res;
    }
  } catch (error) {
    ElMessage({ type: 'error', message: '获取详情出错' });
    imgDeetail.value = res;
  } finally {
    isLoadingDetail.value = false;
  }

  // 记录本次选中的图片ID
  lastSelectedImageId.value = res.id;

  // 跨页保持选中：用 Set 管理，单选场景先清空再放入当前 id
  selectedImageIds.value = new Set([res.id]);
};

// 更新图片
const update = async () => {
  if (!imgDeetail.value.id) return;
  
  isUpdating.value = true;
  
  try {
    const response = await UpdateObjImg(imgDeetail.value.id, {
      title: imgDeetail.value.title,
      description: imgDeetail.value.description,
      gallery: menuId.value,
    });

    if (response.code === 2000) {
      ElMessage({ type: 'success', message: '更新成功' });
      // 更新本地当前页中对应项（仅当前页可见的才更新）
      const index = allImages.value.findIndex(item => item.id === imgDeetail.value.id);
      if (index !== -1) {
        allImages.value[index] = { ...allImages.value[index], ...imgDeetail.value };
      }
      // 刷新左侧图库树（image_count 可能不变，但保持行为一致）
      if (menuTreeRef.value?.getlist) {
        menuTreeRef.value.getlist();
      }
    } else {
      ElMessage({ type: 'error', message: response.msg || '更新失败' });
    }
  } catch (error) {
    console.error('更新图片失败:', error);
    ElMessage({ type: 'error', message: '更新图片时发生错误' });
  } finally {
    isUpdating.value = false;
  }
};

// 删除图片
const handleDeleteImage = async () => {
  if (!imgDeetail.value.id) return;
  
  const confirmResult = await ElMessageBox.confirm(
    '确定删除这张图片？', 
    '提示', 
    { type: 'warning',	distinguishCancelAndClose: true,
				confirmButtonText: '确定',
				cancelButtonText: '取消',
				closeOnClickModal: false, }
  ).catch(() => 'cancel');
  
  if (confirmResult === 'confirm') {
    try {
      const deletedId = imgDeetail.value.id;
      const response = await DelObjImg(deletedId);
      if (response.code === 2000) {
        ElMessage({ type: 'success', message: '删除成功' });
        drawer.value = false;

        // 从选中集合中移除
        selectedImageIds.value.delete(deletedId);
        // 删除后重拉当前页（后端分页：总数由后端维护，重拉即可保持页面饱满）
        loadCurrentPageImages();

        if (menuTreeRef.value?.getlist) {
          menuTreeRef.value.getlist();
        }
      } else {
        ElMessage({ type: 'error', message: response.msg || '删除失败' });
      }
    } catch (error) {
      console.error('删除图片失败:', error);
      ElMessage({ type: 'error', message: '删除图片时发生错误' });
    }
  }
};

// 分页处理函数
const handlePageSizeChange = (newSize: number) => {
  pagination.value.pageSize = newSize;
  pagination.value.currentPage = 1;
};

const handlePageChange = (newPage: number) => {
  pagination.value.currentPage = newPage;
};

// 搜索处理函数 - 带防抖（搜索由后端接口处理）
const handleSearchInput = () => {
  if (searchParams.value.debounceTimer) {
    clearTimeout(searchParams.value.debounceTimer);
  }
  
  searchParams.value.debounceTimer = setTimeout(() => {
    handleSearch();
  }, 500);
};

// 执行搜索
const handleSearch = () => {
  if (menuId.value === 0) return;
  // 搜索时重置到第一页并重新请求后端
  pagination.value.currentPage = 1;
  loadCurrentPageImages();
};

// 搜索框清除按钮
const handleSearchClear = () => {
  if (!searchParams.value.keyword) return;
  handleClearSearch();
};

// 清除搜索条件
const handleClearSearch = () => {
  searchParams.value.keyword = '';
  pagination.value.currentPage = 1;
  loadCurrentPageImages();
};

// 更新菜单
const handleUpdateMenu = () => {
  if (menuTreeRef.value?.getlist) {
    menuTreeRef.value.getlist();
  }
};
</script>

<style lang="scss" scoped>
/* 优化页面布局：撑满 fs-page 容器高度（88vh），页面本身不滚动，超出部分在右侧内容区内部滚动 */
.menu-el-row {
  display: flex;
  height: 100%;
  background-color: #f8f9fa;
  overflow: hidden;
  box-sizing: border-box;
}

.menu-el-row > .el-col {
  padding: 10px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
}

/* 左侧菜单区域 */
.menu-el-row > .el-col:first-child {
  min-width: 240px;
  max-width: 300px;
}

/* 右侧内容区域 */
.menu-el-row > .el-col:last-child {
  flex: 1;
  overflow-y: auto;
  min-width: 0; /* 防止内容溢出 */
}

.menu-box {
  height: 100%;
  display: flex;
  flex-direction: column;
  padding: 10px;
  background-color: #fff;
  box-sizing: border-box;
  border-radius: 12px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  overflow: hidden;
}

/* 图片网格容器 */
.image-grid {
  flex: 1;
  overflow: hidden;
}

.image-list {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding-bottom: 20px;
}

.menu-left-box {
  border-radius: 12px;
}

.ellipsis {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

:deep(.el-upload-list) {
  position: fixed;
  bottom: 20px;
  width: 400px;
  right: 0;
  background: #fff;
  border-radius: 10px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

/* 详情面板加载状态 */
.loading-detail-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 300px;
  color: #909399;
}

/* 详情面板空状态 */
.empty-detail-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 300px;
  color: #909399;
  font-size: 14px;

  padding: 10px;
  max-height: 300px;
  overflow-y: auto;
  z-index: 1000;
}

/* 操作头部区域 */
.action-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  padding: 0 20px;
}

/* 工具行：搜索框靠左 + 上传按钮靠右 */
.toolbar-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin: 20px 20px 20px 0;
}

.toolbar-search {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 输入框：圆角 + 聚焦高亮 */
.toolbar-search :deep(.el-input__wrapper) {
  border-radius: 18px;
  padding-left: 14px;
  box-shadow: 0 0 0 1px #dcdfe6 inset;
  transition: box-shadow 0.2s ease;
}

.toolbar-search :deep(.el-input__wrapper:hover) {
  box-shadow: 0 0 0 1px #b8c0e8 inset;
}

.toolbar-search :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1.5px #0052d9 inset;
}

.toolbar-search :deep(.el-input__prefix .el-icon) {
  color: #909399;
}

/* 搜索按钮：胶囊形，与输入框等高 */
.toolbar-search-btn {
  border-radius: 18px;
  padding: 8px 20px;
  font-weight: 500;
}

/* 上传组件内隐藏 el-upload 自带的列表/容器，只露出按钮 */
.toolbar-upload :deep(.el-upload) {
  margin: 0;
}

.toolbar-upload .el-button {
  display: flex;
  align-items: center;
  gap: 6px;
}

/* 操作按钮区域 - 靠右 */
.action-buttons {
  display: flex;
  gap: 10px;
}
.upload-container {
  flex: 1;
}

/* 搜索结果提示 */
.search-result-tip {
  background: linear-gradient(135deg, #e6f3ff 0%, #f0f7ff 100%);
  border: 1px solid #b3d9ff;
  border-radius: 8px;
  padding: 12px 16px;
  margin: 20px 20px 20px 20px;
  color: #0066cc;
  font-size: 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.clear-search-btn {
  color: #0066cc;
  font-size: 12px;
}

.clear-search-btn:hover {
  color: #0052d9;
}

/* 加载状态样式 */
.loading-state {
  text-align: center;
  padding: 80px 20px;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  margin: 20px 0px;
}

.loading-icon {
  color: #5ea5f8;
  margin-bottom: 20px;
  animation: spin 1.5s linear infinite;
}

.loading-text {
  color: #666;
  font-size: 16px;
}

@keyframes spin {
  0% { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}

.empty-icon {
  color: #c0c4cc;
  margin-bottom: 20px;
}

.empty-text {
  color: #909399;
  font-size: 16px;
  line-height: 1.6;
}

.empty-subtext {
  font-size: 14px;
  color: #c0c4cc;
  margin-top: 8px;
}

/* 图片网格 */
.image-grid {
  padding: 20px;
  background: rgba(255, 255, 255, 0.9);
  border-radius: 16px;
  backdrop-filter: blur(10px);
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
  margin: 0 20px 0 0;
}

.image-list {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 20px;
  width: 100%;
  margin: 0 auto;
  // overflow-y: auto;
  padding:  5px;
}

/* 上传项样式 */
.upload-item {
  width: 100%;
  height: 200px;
}

.upload-beautified {
  width: 100%;
  height: 100%;
  border: 2px dashed #d1d5db;
  border-radius: 16px;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  background: linear-gradient(135deg, #fafbfc 0%, #f8faff 100%);
  position: relative;
  overflow: hidden;
}

.upload-beautified:hover {
  border-color: #0052d9;
  background: linear-gradient(135deg, #f0f7ff 0%, #e6f3ff 100%);
  transform: translateY(-2px);
  box-shadow: 0 8px 25px rgba(0, 82, 217, 0.15);
}

.upload-beautified:active {
  transform: translateY(0);
}

.upload-beautified :deep(.el-upload-dragger) {
  width: 100% !important;
  height: 100% !important;
  border: none !important;
  background: transparent !important;
  padding: 0 !important;
  display: flex !important;
  align-items: center !important;
  justify-content: center !important;
}

.upload-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 20px;
  height: 100%;
  text-align: center;
  gap: 12px;
  width: 100%;
  background: linear-gradient(to right, #fff 0%, #f0f7ff 100%);
}

.upload-icon {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: linear-gradient(135deg, #5ea5f8 0%, #fff 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 8px;
}

.upload-icon .el-icon {
  font-size: 24px;
  color: #5ea5f8;
}

.upload-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.upload-title {
  font-size: 14px;
  font-weight: 600;
  color: #1f2937;
  line-height: 1.4;
}

.upload-subtitle {
  font-size: 12px;
  color: #000;
  line-height: 1.3;
}

.upload-hint {
  font-size: 11px;
  color: #000;
  line-height: 1.2;
}

.upload-button {
  margin-top: 8px;
}

.upload-button .el-button {
  background: linear-gradient(135deg, #5ea5f8 0%, #fff 100%);
  border: none;
  border-radius: 20px;
  padding: 8px 20px;
  font-size: 12px;
  font-weight: 500;
  box-shadow: 0 2px 8px rgba(0, 82, 217, 0.3);
  transition: all 0.3s ease;
	color: black;
}

.upload-button .el-button:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(0, 82, 217, 0.4);
}

/* 图片项样式 */
.item-img {
  width: 100%;
  height: 200px;
  border-radius: 16px;
  background-color: #fff;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  position: relative;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  align-items: center;
}

.item-img:hover {
  transform: translateY(-8px);
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.15);
}

.item-img.ischeck {
  border: 3px solid #0052d9;
  background: linear-gradient(135deg, #f0f7ff 0%, #e6f3ff 100%);
  box-shadow: 0 8px 24px rgba(0, 82, 217, 0.2);
}

.image-container {
  width: 100%;
  height: 140px;
  position: relative;
  overflow: hidden;
}

.image-content {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.4s cubic-bezier(0.4, 0, 0.2, 1);
}

.item-img:hover .image-content {
  transform: scale(1.08);
}

.image-title {
  padding: 12px 8px;
  font-size: 13px;
  color: #333;
  font-weight: 500;
  flex-grow: 1;
  display: flex;
  align-items: center;
  text-align: center;
  width: 100%;
  justify-content: center;
}

.check-indicator {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: linear-gradient(135deg, #0052d9 0%, #003d99 100%);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 8px rgba(0, 82, 217, 0.3);
  animation: checkPulse 0.3s ease-out;
}

@keyframes checkPulse {
  0% { transform: scale(0); }
  50% { transform: scale(1.1); }
  100% { transform: scale(1); }
}

/* 分页样式 - 靠右 */
.pagination-container {
  display: flex;
  width: 100%;
  justify-content: flex-start;
  // margin-top: 20px;
  padding: 0px 20px 20px 0;
}

.pagination-container :deep(.el-pagination) {
  padding: 10px 20px;
  background: #fff;
  border-radius-bottom-left: 12px;
  border-radius-bottom-right: 12px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
}

/* 详情面板 */
.detail-panel {
  background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
  border-radius: 16px;
  padding: 24px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
  
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
}

.detail-header {
  text-align: center;
  margin-bottom: 24px;
  padding-bottom: 20px;
  border-bottom: 1px solid #e5e7eb;
}

.detail-image {
  width:400px;
  height:300px;
  margin: 0 auto 16px;
  
  border-radius: 12px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.1);
}

.detail-title {
  font-size: 18px;
  font-weight: 600;
  color: #1f2937;
  margin: 0;
}

.detail-content {
  flex: 1;
  overflow-y: auto;
}

.form-section {
  margin-bottom: 24px;
}

.section-title {
  font-size: 16px;
  font-weight: 600;
  color: #374151;
  margin: 0 0 16px 0;
  padding-bottom: 8px;
  border-bottom: 2px solid #e5e7eb;
}

.detail-input-group {
  margin-bottom: 16px;
}

.input-label {
  display: block;
  font-size: 14px;
  font-weight: 500;
  color: #374151;
  margin-bottom: 8px;
}

.char-count {
  text-align: right;
  font-size: 12px;
  color: #9ca3af;
  margin-top: 4px;
}

.status-text {
  padding: 8px 12px;
  background: #f4f4f5;
  border-radius: 6px;
  color: #606266;
  font-size: 13px;
}

.detail-actions {
  display: flex;
  gap: 12px;
  margin-top: auto;
  padding-top: 20px;
  border-top: 1px solid #e5e7eb;
}

.detail-actions .el-button {
  flex: 1;
  height: 40px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-weight: 500;
}
/* 空状态左右分布样式 */
.empty-state {
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
  margin: 20px 0px;
  padding: 40px;
  min-height: 300px;
}

.empty-content-wrapper {
  display: flex;
  align-items: center;
  gap: 40px;
  height: 100%;
}

.empty-left-section {
  width: 200px;
}

/* 方块大小的上传组件 */
.empty-left-section .upload-container {
  width: 200px;
  height: 200px;
  margin: 0 auto;
}

.empty-left-section .upload-item {
  width: 100%;
  height: 100%;
}

.empty-left-section .upload-beautified {
  width: 100%;
  height: 100%;
  border-radius: 12px;
}

.empty-left-section .upload-content {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 20px;
  // background: linear-gradient(to right, #fff 0%, #0052d9 100%);
}

.empty-left-section .upload-icon {
  margin-bottom: 15px;
}

.empty-left-section .upload-text {
  text-align: center;
}

.empty-left-section .upload-title {
  font-size: 14px;
  margin-bottom: 5px;
}

.empty-left-section .upload-subtitle,
.empty-left-section .upload-hint {
  font-size: 12px;
  margin-bottom: 5px;
}

.empty-left-section .upload-button {
  margin-top: 15px;
}

.empty-right-section {
  flex: 1;
  max-width: 45%;
  text-align: center;
}

/* 上传进度样式 */
  .custom-upload-item {
    position: fixed;
    top: 60px;
    right: 20px;
    width: 300px;
    background-color: white;
    border: 1px solid #e4e7ed;
    border-radius: 8px;
    box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.1);
    z-index: 1000;
    animation: slideDown 0.3s ease-out;
    pointer-events: none; /* 防止鼠标事件干扰 */
  }
  
  @keyframes slideDown {
    from {
      opacity: 0;
      transform: translateY(-10px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
  
  .upload-item-header {
    padding: 12px 12px 0 12px;
  }
  
  .upload-item-name {
    font-size: 14px;
    color: #333;
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  
  .upload-progress-container {
    padding: 8px 12px 12px 12px;
    display: flex;
    align-items: center;
    gap: 12px;
  }
  
  .upload-progress {
    flex: 1;
  }
  
  .upload-percentage {
    font-size: 12px;
    color: #666;
    min-width: 40px;
    text-align: right;
    transition: opacity 0.3s ease;
  }
  
  /* 确保upload-container容器有相对定位 */
  .upload-container {
    position: relative;
  }
  
  .upload-item {
    /* 保留原有样式，移除相对定位 */
  }
  
  /* 响应式 */
@media (max-width: 1200px) {
  .image-list {
    grid-template-columns: repeat(4, 1fr);
  }
  
  .action-header {
    flex-direction: column;
    align-items: flex-start;
    gap: 15px;
  }
  
  .toolbar-row {
    flex-direction: column;
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .toolbar-search .el-input {
    flex: 1;
  }
}

@media (max-width: 900px) {
  .image-list {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (max-width: 600px) {
  .image-list {
    grid-template-columns: repeat(2, 1fr);
    gap: 15px;
  }
  .item-img {
    height: 220px;
  }
  .image-container {
    height: 160px;
  }
  .upload-item {
    height: 220px;
  }

  .action-header {
    padding: 0 10px;
  }
  
  .pagination-container {
    padding: 20px 10px;
  }
}
</style>