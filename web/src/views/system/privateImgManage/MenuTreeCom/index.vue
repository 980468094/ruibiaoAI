<template>
	<div style="background-color:#fff; height: 100%; display: flex; flex-direction: column;">
		<!-- 顶部操作区域 -->
		<div style="padding: 10px; flex-shrink: 0;">
			<el-button v-if="auth('galleries:Create') || !isLogin" type="primary" :icon="Plus" style="border: 1px solid #fff;width: 100%;" @click="showInput">新建图库</el-button>
			
			<!-- 搜索框 -->
			<div style="margin-top: 10px;" v-if="auth('galleries:Search')">
				<el-input
					v-model="searchKeyword"
					placeholder="搜索图库名称"
					prefix-icon="Search"
					clearable
					@input="handleSearch"
				/>
			</div>
		</div>
		
		<!-- 新建图库输入框 -->
		<div v-if="isVisible" style="display: flex;align-items: center;gap:10px;padding: 10px; flex-shrink: 0;">
			<el-icon><Picture /></el-icon>
			<el-input ref="dynamicInput" v-model="input" placeholder="未命名图库" @keyup.enter="add"/>
			<el-button type="primary" size="small" @click="add">确定</el-button>
		</div>
		
		<!-- 图库列表区域 - 继承父容器滚动行为 -->
		<div style="flex: 1; margin-top:10px; position: relative;">
			<div 
				style="align-items: center;cursor: pointer;" 
				v-for="(item,idx) in paginatedFiles" 
				:key="idx" 
				:class="`${ item.isCheck ? 'isCheck flex' : 'flex'}`" 
				@click="chooseItem(item)"
			>
				<div class="file-item">
					<el-icon><Picture /></el-icon>
					
					<div style="flex: 2;">
						<el-tooltip v-if="item.title.length>8" class="box-item" effect="dark" :content="item.title"  placement="top-start">
							<span  style="cursor: pointer;"> {{ item.title.slice(0,8) + '...'}}</span>
						</el-tooltip>
						<span v-else  style="cursor: pointer;">{{ item.title }}</span>
						<span style="color: #999;">（{{item.num}}）</span>
					</div>
				</div>
			
				<img src="../../../../assets/删除.png" alt="" width="15 " v-if="auth('galleries:Delete')" @click.stop="deleteFile(item,item.key)" style="margin-right: 10px;">
			</div>

			<!-- 分页：图库数量超过单页条数时显示 -->
			<div class="pagination-container" v-if="filteredFiles.length > pageSize">
				<el-pagination
					v-model:current-page="currentPage"
					:page-size="pageSize"
					:total="filteredFiles.length"
					layout="prev, pager, next"
					background
					small
					@current-change="handleCurrentChange"
				/>
			</div>
			
			<!-- 空状态 -->
			<div v-if="filteredFiles.length === 0" style="text-align: center; padding: 20px; color: #999;">
				{{ searchKeyword ? '未找到匹配的图库' : '暂无图库' }}
			</div>
		</div>
		
		
	</div>
</template>

<script lang="ts" setup>
import { Plus } from '@element-plus/icons-vue'
import { ref, nextTick, reactive, watch, onMounted, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { GetList,AddObj,DelObj } from '../api'
import {auth} from '/@/utils/authFunction'
import { Session } from '/@/utils/storage'
import { storeToRefs } from 'pinia'
import { useUserInfo } from '/@/stores/userInfo'
import { useLoginModal } from '/@/stores/loginModal'
const loginModal = useLoginModal()
const { userInfos } = storeToRefs(useUserInfo())
// 匿名可见「新建图库」（点击才提示登录）；登录后仍由按钮权限控制
const isLogin = computed(() => !!userInfos.value.username)
const props = defineProps({
  modelValue: {
    type: Number,
    default: 0,
    required: true,
  },
  num:{
    type:Number
  }
});

const emit = defineEmits<{
  (e: 'treeClick', key: number): void;
  (e: 'deleteDept', key: number): void;
  (e: 'update:modelValue', value: number): void;
}>();

interface imgFile {
  title: String;
  key: String;
  num: Number,
  isCheck: Boolean
}

// 响应式数据
const input = ref('')
const isVisible = ref(false)
const dynamicInput = ref(null)
const searchKeyword = ref('')
const currentPage = ref(1)
const pageSize = ref(10)
const key = ref(1)
const current = ref(0)
// 存储当前选中的id，用于在重新加载数据后恢复选中状态
const selectedId = ref<number | null>(null)

// 原始图库数据
const originalFiles = reactive<imgFile[]>([])

// 计算属性：过滤后的图库列表
const filteredFiles = computed(() => {
  if (!searchKeyword.value) {
    return originalFiles;
  }
  
  return originalFiles.filter(item => 
    item.title.toLowerCase().includes(searchKeyword.value.toLowerCase())
  );
});

// 计算属性：分页后的图库列表
const paginatedFiles = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value;
  const end = start + pageSize.value;
  return filteredFiles.value.slice(start, end);
});

// 显示新建图库输入框
const showInput = function(){
  // 点「新建图库」内容才提示登录（匿名弹窗，已登录放行）
  if (!loginModal.requireLogin()) return;
  isVisible.value = true
  // 输入框显示立即获取焦点
  nextTick(() => {
    dynamicInput.value?.input?.focus()
  })
}

// 获取图库列表
const getlist = async function(){
 try {
    const response = await GetList({ page: 1, limit: 100 });
    if (response && response.data) {
      // 清空现有数据
      originalFiles.length = 0;
      
      // 将接口返回的数据格式化并添加到originalFiles
      response.data.forEach((item: any, index: number) => {
        // 检查是否有保存的选中id，如果有且匹配则设置为选中状态
        const shouldBeChecked = selectedId.value !== null 
          ? item.id === selectedId.value 
          : index === 0; // 默认选中第一个
          
        originalFiles.push({
          title: item.name,
          key: item.id,
          num: Number(item.image_count),
          isCheck: shouldBeChecked
        });
      });
      
      // 如果有数据，更新key的值
      if (originalFiles.length > 0) {
        key.value = parseInt(originalFiles[originalFiles.length - 1].key as string) + 1;
        
        // 找到选中的项并传递给父组件
        const selectedItem = originalFiles.find(item => item.isCheck) || originalFiles[0];
        const selectedKey = parseInt(selectedItem.key as string);
        emit('treeClick', selectedKey);
        emit('update:modelValue', selectedKey);
      }
    }
  } catch (error) {
    console.error('获取图库列表失败:', error);
    ElMessage.error('获取图库列表失败');
  }
}

// 页面初始化时调用GetList接口
onMounted(() =>  {
 // 匿名浏览不自动拉图库列表（避免 401 自动弹登录），点菜单可自由进入本页
 if (Session.get('token')) getlist()
});
// 弹窗登录后组件复用不重新挂载，监听登录态变化主动刷新图库列表
watch(() => userInfos.value.username, (val) => {
 if (val) getlist()
});

// 暴露getlist方法给父组件
defineExpose({
 getlist
});

// 添加图库
const add = async function(){
	isVisible.value = false
	const l = input.value
	input.value = ''
	
	// 添加确认对话框
	ElMessageBox.confirm(
	  `确定要创建名为"${l}"的图库吗？`,
	  '确认创建',
	  {
	    confirmButtonText: '确定',
	    cancelButtonText: '取消',
	    type: 'info',
	  }
	).then(async () => {
	  // 调用AddObj接口创建新图库
	  try {
		  const response = await AddObj({ name: l });
		  if (response && response.code==2000) {
			  // 重新获取列表
			  getlist()
			  // 重置搜索和分页
			  searchKeyword.value = ''
			  currentPage.value = 1
			  // 显示成功提示
			  ElMessage.success('创建图库成功');
		  }
	  } catch (error) {
		  console.error('创建图库失败:', error);
		  ElMessage.error('创建图库失败');
	  }
	}).catch(() => {
	  // 用户取消创建
	  ElMessage({ type: 'info', message: '已取消创建' });
	});
}

// 选择图库项
const chooseItem = function(item: imgFile){
	// 清空所有项的选中状态
	originalFiles.forEach((file: imgFile) => {
		file.isCheck = file.key === item.key;
	});
	
	const selectedKey = parseInt(item.key as string);
	// 保存选中的id
	selectedId.value = selectedKey;
	emit('treeClick', selectedKey);
	emit('update:modelValue', selectedKey);
}

// 搜索处理
const handleSearch = function() {
  // 搜索时重置到第一页
  currentPage.value = 1;
}

// 分页大小改变
const handleSizeChange = function(newSize: number) {
  pageSize.value = newSize;
  currentPage.value = 1; // 重置到第一页
}

// 当前页改变
const handleCurrentChange = function(newPage: number) {
  currentPage.value = newPage;
}

// 监听图片数量变化
watch(()=>{
  return props.num
},async (newVal)=>{
  if (originalFiles.length > 0 && originalFiles[current.value]) {
    originalFiles[current.value].num = newVal
  }
},{immediate: true} )

// 删除图库
const deleteFile = function(res:imgFile, idx:Number){
	ElMessageBox.confirm(
    `"${res.title}"及图库内所有图片将被删除`,
    '确认删除？',
    {
      confirmButtonText: '确认',
      cancelButtonText: '取消',
      type: 'warning',
    }
  )
    .then(async () => {
		const response = await DelObj(idx)
		if(response.code==2000){
			ElMessage({
				type: 'success',
				message: '删除成功',
			})
			getlist()
			emit('deleteDept', idx)
		}
    })
    .catch(() => {
    //   ElMessage({
    //     type: 'info',
    //     message: '取消删除',
    //   })
    })
}
</script>

<style lang="scss" scoped>
.file-item{
	display: flex;
	color: #59595A;
	gap: 10px;
	padding: 10px;
	align-items: center;
	height: 100%;
	flex: 2;
}
.isCheck{
	color: #0260F9;
	background-color: #E3EFFF;
}
.flex {
	display: flex;
	justify-content: space-between;
}

// 分页容器 - 固定在底部
.pagination-container {
	position: sticky;
	bottom: 20px;
	left: 0;
	right: 0;
	padding: 5px 10px;
	display: flex;
	justify-content: center;
	background-color: #fff;
	z-index: 10;
	border-top: 1px solid #f0f0f0;
}

// 分页组件样式调整
:deep(.el-pagination) {
  .el-pagination__total,
  .el-pagination__jump {
    font-size: 12px;
  }
  
  .btn-prev,
  .btn-next,
  .el-pager li {
    min-width: 28px;
    height: 28px;
    line-height: 28px;
    font-size: 12px;
  }
  
  .el-pagination__sizes {
    .el-input__inner {
      height: 28px;
      line-height: 28px;
      font-size: 12px;
    }
  }
}
</style>