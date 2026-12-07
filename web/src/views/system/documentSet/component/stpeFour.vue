<template>
  <!-- 顶部信息栏：任务名称 + 统计 + 操作按钮 -->
  <div class="four-header">
    <div class="fh-task">
      <span class="fh-label">任务名称</span>
      <el-tooltip :content="documentInfoStore.task_name" placement="top" :show-after="300">
        <span class="fh-name">{{ documentInfoStore.task_name }}</span>
      </el-tooltip>
    </div>
    <div class="fh-stats" v-if="activeName === 'first'">
      <div class="fh-stat">
        <span class="fh-stat-num">{{ cataInfo.total_chapters ?? 0 }}</span>
        <span class="fh-stat-label">总计章节</span>
      </div>
      <div class="fh-divider"></div>
      <div class="fh-stat">
        <span class="fh-stat-num">{{ cataInfo.have_words ?? 0 }}</span>
        <span class="fh-stat-label">实际字数</span>
      </div>
    </div>
    <div class="fh-actions">
      <template v-if="!isPaused">
        <el-button type="primary" v-if="!isrewrite" @click="oneClick({task_id:documentInfoStore.task_id},true)">一键编写</el-button>
        <el-button type="primary" v-else @click="isRewrite({task_id:documentInfoStore.task_id},true)">重新编写</el-button>
        <el-button type="warning" :disabled="!isGenerating" @click="handlePause">暂停</el-button>
      </template>
      <template v-else>
        <el-button type="primary" @click="handleResume">继续剩余</el-button>
        <el-button @click="isPaused = false">取消</el-button>
      </template>
      <el-button :disabled="!isSeccess && route.query.step !== '3'" type="primary" plain @click="dialogVisiable=true">导出</el-button>
    </div>
  </div>
  <el-row class="loading-container loading-container" gutter="30" >
    <el-tabs v-model="activeName" class="demo-tabs" @tab-click="handleClick">
        <el-tab-pane label="目录模式" name="first">
          <div class="catalog-mode">
            <!-- 左栏：商务模板 -->
            <div class="template-panel">
              <div class="panel-head">
                <span class="panel-title">商务模板</span>
                <span class="panel-sub">拖拽模板至右侧目录插入</span>
              </div>
              <div class="tp-tools">
                <el-select v-model="libraryMode" size="small" style="width: 120px">
                  <el-option label="当前资信库" value="current" />
                  <el-option label="全部" value="all" />
                </el-select>
                <el-input v-model="templateSearch" size="small" placeholder="搜索模板" clearable />
              </div>
              <div class="tp-list">
                <div v-for="tpl in filteredTemplates" :key="tpl.id"
                     class="tp-item" draggable="true"
                     @dragstart="onTemplateDragStart($event, tpl)"
                     @dragend="onExternalDragEnd">
                  <span class="tp-name" :title="tpl.description">{{ tpl.name }}</span>
                  <el-button text type="primary" size="small" @click="openTemplatePreview(tpl)">预览</el-button>
                </div>
                <el-empty v-if="!filteredTemplates.length" description="暂无商务模板" :image-size="50" />
              </div>
            </div>

            <!-- 右栏：目录树 -->
            <!-- 右栏：目录树。外部模板拖入用捕获阶段监听：el-tree draggable 会在节点上 stopPropagation 拦截 dragover/drop，
                             冒泡监听永远收不到；捕获阶段先于树节点处理器执行，模板拖拽时手动阻止默认并截停事件，不干扰树内部排序 -->
            <div class="tree-panel" @dragover.capture="onExternalDragOver" @drop.capture="onExternalDrop" @dragend="onExternalDragEnd">
              <div class="panel-head">
                <span class="panel-title">目录结构</span>
                <span v-if="isMixedBidType" class="panel-legend">
                  <span class="legend-item"><span class="cat-bid-type business">商</span>商务标</span>
                  <span class="legend-item"><span class="cat-bid-type technical">技</span>技术标</span>
                </span>
                <el-button size="small" type="primary" plain @click="openAddNodeDialog(null)">新增章节</el-button>
              </div>
              <el-empty v-if="!treeData.length" description="暂无目录，可新增章节或拖入商务模板" :image-size="60" />
              <el-tree ref="treeRef" :data="treeData" node-key="id" draggable default-expand-all
                       :allow-drop="allowDrop" :expand-on-click-node="false"
                       @node-drop="onNodeDrop" @node-drag-leave="onNodeDragLeave">
                <template #default="{ data }">
                  <div class="cat-node" :data-node-id="data.id">
                    <!-- 标书类型徽章：仅混合模式(技术和商务)时显示 -->
                    <span v-if="isMixedBidType" class="cat-bid-type" :class="data.is_business ? 'business' : 'technical'">
                      {{ data.is_business ? '商' : '技' }}
                    </span>
                    <span class="cat-title" :class="{ leaf: isLeaf(data) }">{{ data.title }}</span>
                    <span v-if="isLeaf(data)" class="cat-status" :class="data.isLoading ? 'writing' : data.status === 1 ? 'done' : 'todo'">
                      {{ data.isLoading ? '编写中' : data.status === 1 ? '已编写' : '待编写' }}
                    </span>
                    <span class="cat-spacer"></span>
                    <el-input-number v-if="isLeaf(data) && !data.is_business" :model-value="data.word_count" size="small"
                                     :min="0" :max="10000" controls-position="right"
                                     @change="(val: number) => updateWordCount(data, val)" />
                    <span class="cat-actions">
                      <el-button v-if="!isLeaf(data)" text size="small" class="act-btn act-btn--primary" @click="openAddNodeDialog(data)">+节点</el-button>
                      <el-button text size="small" class="act-btn act-btn--primary" @click="handleEdit(0, data, '修改章节')">修改</el-button>
                      <el-button text size="small" class="act-btn act-btn--danger" @click="handleDel(0, data)">删除</el-button>
                      <el-button text size="small" class="act-btn" @click="handleView(data)">预览</el-button>
                      <el-button v-if="isLeaf(data) && data.status !== 1" text size="small" class="act-btn act-btn--success"
                                 :loading="data.isLoading" @click="handleBx(data)">开始编写</el-button>
                    </span>
                  </div>
                </template>
              </el-tree>
            </div>

            <!-- 模板预览弹窗 -->
            <el-dialog class="tpl-preview-dialog" v-model="previewVisible" width="min(960px, 92vw)" top="6vh"
                       :title="previewTitle" destroy-on-close>
              <div class="md-preview-body" v-loading="previewLoading" element-loading-text="模板内容加载中...">
                <div v-if="previewHtml" class="md-preview" v-html="previewHtml"></div>
                <el-empty v-else-if="!previewLoading" description="该模板暂无预览内容" :image-size="90" />
              </div>
            </el-dialog>

            <!-- 新增章节/节点弹窗 -->
            <el-dialog title="新增" v-model="addNodeVisible" width="480px">
              <el-form label-width="100px">
                <el-form-item :label="addNodeParent ? '子节点名称' : '章节名称'" required>
                  <el-input v-model="addNodeTitle" placeholder="请输入名称" />
                </el-form-item>
              </el-form>
              <template #footer>
                <el-button @click="addNodeVisible = false">取消</el-button>
                <el-button type="primary" @click="submitAddNode">确定</el-button>
              </template>
            </el-dialog>
          </div>

        </el-tab-pane>
        <el-tab-pane label="正文模式" name="second" :disabled="isLoading">
          <stpeFourMenu ref="menuRef" @textWrite="handleBx" @getCatalogue="getCatalogue" :isSeccess="isSeccess"/>
        </el-tab-pane>
    </el-tabs>
  </el-row>
  <el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;" :title="title" v-model="isEdit" width="480px" top="15vh" @close="closeDialog">
		  <div >
				<el-form
					ref="ruleFormRef"
					:model="ruleForm"
					:rules="rules"
					class="demo-ruleForm"
					status-icon
					label-position="top"
				>
        <el-form-item label="章节名称" prop="title" >
						<el-input v-model="ruleForm.title" :disabled="ruleForm.flag"/>
					</el-form-item>
					<el-form-item label="目标字数" prop="size" v-if="ruleForm.flag">
            <el-alert type="info" show-icon :closable="false"> 
               <p> 设置章节生成的目标字数，范围为100-10000字</p>
            </el-alert>
					<el-input-number v-model="ruleForm.size" :min="100" :max="10000" style="margin-top: 10px;"/>
					</el-form-item>
				</el-form>
		  	</div>
		  	<template #footer>
				<span class="dialog-footer">
					<el-button @click="closeDialog()">取消</el-button>
					<el-button type="primary" @click="saveDialog()">
					确定
					</el-button>
				</span>
		  	</template>
	</el-dialog>
   <el-dialog class="my-custom-dialog" :append-to-body="false"  width="60%" style="border-radius: 10px;" title="导出设置" v-model="dialogVisiable" top="0" @close="closeDialog1">
    <stpeExport @closeDialog="closeDialog1"/>
  </el-dialog>
</template>

<script setup lang="ts">
import { nextTick,onMounted,onUnmounted,ref , reactive, shallowRef, computed, watch} from 'vue';
import { useRoute, useRouter } from 'vue-router'
import type { TabsPaneContext, FormInstance, FormRules } from 'element-plus'
import stpeFourMenu from './stpeFourMenu.vue';
import * as fileApi from '../api';
import { ElMessageBox,ElMessage,ElLoading } from 'element-plus'
import { Loading } from '@element-plus/icons-vue'
import { documentInfo } from '/@/stores/documentSetInfo'
import { SSEPostClient } from '/@/utils/ssePostClient';
import { getBaseURL } from '/@/utils/baseUrl';
import { request } from '/@/utils/service';
import { SSEFetchService } from '/@/utils/sseService';
import { countWords } from '/@/utils/wordCount';
import { processImages } from './data';
import stpeExport from './stpeExport.vue';
import { IncrementalMarkdownCompiler } from '../prosemirror/incrementalMd';

const documentInfoStore = documentInfo()
const router = useRouter()

const emit = defineEmits(['nextStep']);

const step = function(id:number){
  emit('nextStep',id)
}

const dialogVisiable = ref(false);
function closeDialog1() {
	dialogVisiable.value = false;
}
const activeName = ref('first')
const isEdit = ref(false)
const menuRef = ref(null)
// 列表
// 定义基础数据项接口
interface Item {
  id: number;
  parent_id: number | null;
  modifier_name: string | null;
  creator_name: string | null;
  create_datetime: string;
  update_datetime: string;
  description: string | null;
  modifier: string | null;
  dept_belong_id: number | null;
  catalogue_title: string;
  level: number;
  sort_order: number;
  content: string;
  word_count: number;
  status: number;
  creator: string | null;
  task: number;
  // 标记节点是否属于商务标章节（商务标不设字数）
  is_business?: boolean;
  // 新增字段用于存储SSE连接实例
  sseConnection?: SSEPostClient | null;
  // 标记节点是否正在加载中
  isLoading?: boolean;
  // 子节点会在转换过程中添加
  children?: TreeItem[];
}

// 定义树形结构项接口（继承Item并添加children）
interface TreeItem extends Item {
  children?: TreeItem[];
}
const isLoading = ref(true);
// let tableData = ref<Item[]>([])
// 弹框数据
const formSize = ref('default')
const ruleFormRef = ref<FormInstance>()
let ruleForm = reactive<RuleForm>({
    title: '',
    size: 100,
    flag: 'size'
})

const rules = reactive<FormRules<RuleForm>>({
  title: [
    { required: true, message: '章节名称不能为空', trigger: 'blur' },
  ],
  size: [
    { required: true, message: '', trigger: 'blur' },
  ],
})
// 保存当前点击数据用于保存的时候用
const currentId = ref(0)
const currentData = ref({})
const title = ref('')
// 点击展开弹框
const handleEdit = (index: number, row: User,title: string) => {
  isEdit.value = true
  currentId.value = index
  currentData.value = row
  ruleForm.flag = title == '设置字数'
  // 使用catalogue_title获取正确的章节名称
  ruleForm.title = row.title
  ruleForm.size = row.word_count ?? 100

}
// 内联修改目标字数并保存（商务标章节不允许设置字数）
const updateWordCount = (row: any, val: number) => {
  if (!row || val == null || row.is_business) return
  row.word_count = val
  fileApi.UpdateObjZj({ ...row, word_count: val }).then((res: any) => {
    if (res.code === 2000) {
      ElMessage.success('字数已更新')
    } else {
      ElMessage.error(res.message || '保存失败')
    }
  }).catch(() => {
    ElMessage.error('字数保存失败')
  })
}
// 预览章节 - 切换到正文模式并选中当前章节
const handleView = (row: User) => {
  // 切换到正文模式
  activeName.value = 'second'
  // 将当前选中的章节ID存储到documentInfoStore中，供子组件获取
  documentInfoStore.selectedChapterId = row.id

  documentInfoStore.currentNode = row
  // 检查是否已经有缓存的内容
  if (documentInfoStore.clientSides[row.id]) {
    // 使用nextTick确保DOM更新完成后再调用子组件方法
    // nextTick(() => {
    //   if (menuRef.value && typeof (menuRef.value as any).handleNodeClick === 'function') {
    //     (menuRef.value as any).handleNodeClick(row);
    //   }
    // });
    return; // 如果有缓存，直接返回，避免重复请求
  }
  
  // 没有缓存且章节已生成时，才从服务器获取内容
  if(route.query.id && row.status === 1&&!documentInfoStore.clientSides[row.id]){
    getCatalogue(row.id,row);
  }
}
const getCatalogue = (id: number, row?: TreeItem) => {
  fileApi.GetCatalogue(id).then(res => {
    if (res.code === 2000) {
      const l = processImages(res.data[0].content);
      // 计算实际字数：必须与后端 word_budget.count_words 同口径（AC4）
      const wordCount = countWords(l);

      // 优先使用 tableData 中的 word_count（用户可能在目录模式修改过）
      const tableNode = findNodeRecursive(documentInfoStore.tableData, id);
      const wordCountFromTable = tableNode?.word_count;
      const wordCountFromApi = res.data[0]?.word_count;

      documentInfoStore.clientSides[id] = {
        html: l,
        ...res.data[0],
        have_words: wordCount,
        word_count: wordCountFromTable ?? wordCountFromApi ?? 4000,
        isLoading: false
      };
    } else {
      ElMessage.error(res.message || '获取目录失败');
    }
  }).catch(error => {
    console.error('获取目录内容失败:', error);
    ElMessage.error('获取目录内容失败');
  });
}
// 切换tab
const handleClick = (tab: TabsPaneContext, event: Event) => {
  // 第一次切换正文模式且之前没有点击过预览
  if(tab.props.name==='second' && !documentInfoStore.selectedChapterId){
    const firstLeafNode = findFirstLeafNode(documentInfoStore.tableData);
    if(route.query.id && firstLeafNode.status === 1&&!documentInfoStore.clientSides[firstLeafNode.id]){
      documentInfoStore.selectedChapterId = firstLeafNode.id
      getCatalogue(firstLeafNode.id);
    } else {
      const str = {
        html: '',
        total_words: firstLeafNode.total_words,
        have_words: 0,
        title: firstLeafNode.title,
        id: firstLeafNode.id
      }
     documentInfoStore.clientSides[firstLeafNode.id] = !documentInfoStore.clientSides[firstLeafNode.id]? str : documentInfoStore.clientSides[firstLeafNode.id]
    }
  }
}
/**
 * 从树形数据中递归删除指定ID的节点
 * @param nodes 节点数组
 * @param targetId 目标ID
 * @returns 是否成功删除
 */
function deleteNodeRecursive(nodes: TreeItem[], targetId: number): boolean {
  for (let i = 0; i < nodes.length; i++) {
    if (nodes[i].id === targetId) {
      nodes.splice(i, 1);
      return true;
    }
    if (nodes[i].children && nodes[i].children.length > 0) {
      if (deleteNodeRecursive(nodes[i].children, targetId)) {
        // 如果子节点被删除，检查父节点的children数组是否为空
        if (nodes[i].children.length === 0) {
          // 如果父节点没有子节点了，删除children属性或设置为空数组
          delete nodes[i].children;
        }
        return true;
      }
    }
  }
  return false;
}

const handleDel = async (index: number, row: User) => {
  const str = !row.children||row.children.length == 0
  const l = documentInfoStore.clientSides[row.id]
  let arr = ''
  if(str){
     arr = l ? '该章节已生成正文确认删除？' : '该章节确认删除？'
  } else{
    arr = '该章节以及其下的子章节也将一并删除，确认删除吗?'
  }
  ElMessageBox.confirm(
    `${arr}`,
    '删除章节',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    }
  ).then(() => {
    fileApi.delObjThtree(row.id).then(res=>{
      if(res.code == 2000){
        ElMessage.success('删除成功')
        // 从documentInfoStore.tableData中删除对应ID的节点
        if (documentInfoStore.tableData && documentInfoStore.tableData.length > 0) {
          // 创建tableData的副本，以便能够正确触发响应式更新
          const tableDataCopy = [...documentInfoStore.tableData];

          // 使用现有的deleteNodeRecursive函数删除节点
          const deleted = deleteNodeRecursive(tableDataCopy as TreeItem[], row.id);

          if (deleted) {
            // 更新documentInfoStore中的tableData
            documentInfoStore.setTableData(tableDataCopy);
          } else {
            console.warn(`未在tableData中找到ID为${row.id}的节点`);
          }
        }

        // 清理相关的clientSides数据
        if (documentInfoStore.clientSides[row.id]) {
          delete documentInfoStore.clientSides[row.id];
        }
      }
    })
  })
}
/**
 * 递归查找目标节点
 * @param nodes 节点数组
 * @param targetId 目标ID
 * @returns 找到的节点或null
 */
function findNodeRecursive(nodes: Item[], targetId: number): Item | null {
  for (const node of nodes) {
    // 如果当前节点是目标节点，返回它
    if (node.id === targetId) {
      return node;
    }
    // 如果有子节点，递归查找
    if (node.children && node.children.length > 0) {
      const found = findNodeRecursive(node.children, targetId);
      if (found) {
        return found;
      }
    }
  }
  return null;
}

/**
 * 查找根目录节点
 * @param nodes 节点数组
 * @param currentNode 当前节点
 * @returns 根目录节点
 */
function findRootRecursive(nodes: Item[], currentNode: Item): Item {
  // 如果当前节点是根节点（parent_id为null），返回它
  if (currentNode.parent_id === null) {
    return currentNode;
  }

  // 否则查找父节点并递归
  for (const node of nodes) {
    if (node.id === currentNode.parent_id) {
      return node;
    }

    if (node.children && node.children.length > 0) {
      const parent = findNodeRecursive(node.children, currentNode.parent_id!);
      if (parent) {
        return findRootRecursive(nodes, parent);
      }
    }
  }

  // 理论上不会走到这里，因为数据应该是完整的树形结构
  return currentNode;
}

// 查找树中第一个没有子节点的节点（叶子节点）
const findFirstLeafNode = (treeData: TreeNode[]): TreeNode | null => {
  for (const node of treeData) {
    // 如果当前节点没有子节点，返回该节点
    if (!node.children || node.children.length === 0) {
      return node;
    } else {
      // 递归查找子节点
      const leafNode = findFirstLeafNode(node.children);
      if (leafNode) {
        return leafNode;
      }
    }
  }
  return null; // 如果没有找到叶子节点
};
/**
 * 根据ID查找其所在的根目录
 * @param treeData 嵌套的树形结构数据
 * @param targetId 目标ID
 * @returns 根目录节点，如果未找到则返回null
 */
function findRootDirectory(treeData: Item[], targetId: number): Item | null {
  // 首先找到目标节点
  const targetNode = findNodeRecursive(treeData, targetId);

  if (!targetNode) {
    console.warn(`未找到ID为${targetId}的节点`);
    return null;
  }

  // 查找根目录
  return findRootRecursive(treeData, targetNode);
}
const trimBeforeBracket = (str) => {
  // 匹配第一个 [ 或 { 及其后面的所有字符
  const match = str.match(/([\[{].*)/);
  // 如果匹配到则返回匹配结果，否则返回原字符串
  return match ? match[1] : str;
}
const isSeccess = ref(false)
const sseCheckNode = function(id){
   const tableData = documentInfoStore.tableData
  const node = findNodeRecursive(tableData,id);
  if (node) {
    // 如果节点已有SSE连接，先关闭它
    if (node.sseConnection) {
      node.sseConnection.close();
    }

    // 设置加载状态为true
    node.isLoading = true;
    // 触发表格重新渲染
    documentInfoStore.setTableData(tableData)
  }
}
const isrewrite = ref(false)
const isPaused = ref(false)
const isGenerating = ref(false)  // 正在生成中(启动后→完成/暂停前)
const userPaused = ref(false)  // 用户主动暂停(抑制 end 兜底报错)
let sseClient:any
// 递归遍历树结构，将所有节点的status改为0
const resetAllNodeStatus = (treeData) => {
  if (!treeData || !Array.isArray(treeData)) return;

  treeData.forEach(node => {
    // 将当前节点的status改为0
    node.status = 0;
    node.isLoading = false;
    // 如果有子节点，递归处理
    if (node.children && node.children.length > 0) {
      resetAllNodeStatus(node.children);
    }
  });
};

const isRewrite = function(postData,flag){
  if (sseClient) {
    sseClient.close();
  }
  // 将tableData.value中所有节点的status改为0
  resetAllNodeStatus(tableData.value);
  documentInfoStore.clientSides = {}
  documentInfoStore.setTableData(tableData.value)
  isSeccess.value = false
  postData.isrewrite = isrewrite.value
  sseClient = writecontent(postData,flag)
}
const oneClick = function(postData,flag){
  isPaused.value = false  // 新开始,重置暂停态
  userPaused.value = false  // 清除主动暂停标记
  isGenerating.value = true  // 标记生成中,启用暂停按钮
  if (sseClient) { sseClient.close(); sseClient = null }  // 避免双连
  sseClient = writecontent(postData,flag)
  isrewrite.value = true
}

const handlePause = async () => {
  if (!documentInfoStore.task_id) return
  userPaused.value = true  // 标记用户主动暂停,抑制 end 兜底报错
  try {
    // 使用 request 工具,自动携带 Authorization JWT 头
    await request({
      url: '/api/writecontent/pause/',
      method: 'POST',
      data: { task_id: documentInfoStore.task_id }
    })
  } catch (e) {
    console.warn('暂停请求失败(后端可能已退出):', e)
  }
  // 断当前 SSE(兜底;后端主循环收暂停自 break)
  if (sseClient) {
    sseClient.close()
    sseClient = null
  }
  isGenerating.value = false
  isPaused.value = true
}

const handleResume = () => {
  if (!documentInfoStore.task_id) return
  isPaused.value = false
  userPaused.value = false
  // 继续剩余:重发 only_remaining=true
  oneClick({ task_id: documentInfoStore.task_id, only_remaining: true }, true)
}

// 增量编译器缓存（按章节 ID）
const mdCompilers = new Map()

const writecontent = function(postData,flag){
  let sseClient = new SSEPostClient()
    // 记录是否收到完整完成事件，用于流提前结束（后端中断）时兜底提示
    let completed = false
    sseClient.connect(getBaseURL() + `api/writecontent/`, {},postData)
    let loads
    if(flag){
      loads = ElLoading.service({
        lock: true,
        target:'.loading-container',
        text: '正在检查招标文件，请勿离开当前页面',
        background: '#ffffff00',
      })
    }
  //  writecontent.connect(getBaseURL() + `writecontent/?rewrite_flag=true&task_id=${documentInfoStore.task_id}`, {})
  sseClient.on('message', (event) => {
  //  console.log('SSE数据连接===》',event)
    if(event.data.includes('batch_paused')){
      isPaused.value = true
      userPaused.value = false  // 后端确认暂停,清除标记
      if (sseClient) {
        sseClient.close()
        sseClient = null
      }
    } else if(event.data.includes('question_starting')){
      const str = trimBeforeBracket(event.data)
      const res = JSON.parse(str)
    //  console.log('SSE数据连接===》',res)
      const dataArray = Array.isArray(res) ? res : [res];

      // 统一处理：正文内容与进度分离
      // - chunk/result 非空 → 正文流式输出，正文覆盖进度
      // - progress 非空 → 仅展示进度，不污染正文
      const updateClientSide = (item) => {
        const chunk = item.chunk || item.result || ''
        const prev = documentInfoStore.clientSides[item.id] || { html: '' }
        // 服务端帧里的 have_words 不是"单帧增量"：chunk 事件带的是「该章累计全文」
        // （markdown）的口径统一计数（后端 write_full_content.py 先累计再 count_words），
        // progress 事件恒为 0。两者都不适合直接铺开：chunk 计的是未清洗的 markdown
        // （含图片 URL），章节完成换成清洗后的 HTML 会合法地变小。
        // 所以这里只保留 store 里的累计值（由增量编译落盘后 updateWordCount → countWords
        // 维护），不回退；章节完成时以 question_complete 的 result（权威 HTML）
        // 经编辑器重算出的最终值为准。
        const haveWords = prev.have_words ?? 0
        if (chunk) {
          // 正文到达：累积正文，清除进度（正文覆盖进度）
          // 用 ...prev 保留 word_count 等已有字段，避免目标字数被流式更新清掉
          const str = processImages((prev.html || '') + chunk)
          documentInfoStore.clientSides[item.id] = { ...prev, html: str, ...item, word_count: prev.word_count ?? item.word_count ?? item.total_words ?? 4000, have_words: haveWords, progress: '', isLoading: true }

          // 增量编译：Markdown 累积全文 → ProseMirror JSON
          incrementCompileToJson(item.id, str)
        } else {
          // 仅进度消息：保留正文，只更新进度字段
          documentInfoStore.clientSides[item.id] = { ...prev, ...item, html: prev.html || '', have_words: haveWords, isLoading: true }
        }
      }

      if(!flag){
        const currentId = postData.current?.id;
        if (currentId) {
          updateClientSide(res[0])
        }
      }else {
        loads.close()
        dataArray.forEach(item=>{
          // 编写到哪个节点对应的节点loading
          sseCheckNode(item.id)
          updateClientSide(item)
        })
      }

    } else if(event.data.includes('question_complete')){
      // 单节点/批量模式都需处理：complete 携带清洗后的最终正文，
      // 必须覆盖流式阶段累积的原始 markdown（含工具调用前的叙述性消息）
      const str = trimBeforeBracket(event.data)
      const res = JSON.parse(str)
      const currentId = res[0].id;

      if(documentInfoStore.clientSides[currentId]){
        // 完成事件携带清洗后的最终 HTML 正文（后端写入链已归一），覆盖流式累积的 md 混排
        const authoritative = res[0].result
        const side = documentInfoStore.clientSides[currentId]
        side.isLoading = false
        let finalHtml = ''
        if (authoritative) {
          finalHtml = processImages(authoritative)
        } else if (!side.html) {
          finalHtml = processImages(res[0].chunk) || processImages(authoritative) || ''
        } else {
          finalHtml = side.html
        }

        // 流式阶段 contentJson 是 markdown-it(html:false) 增量编译的，会把正文里的原始
        // HTML(表格/图库占位符/mermaid)当纯文本转义，显示成 <table>… 等裸标签。
        // （schema 节点名已与 tiptap 扩展对齐，见 prosemirror/schema.ts，表格/列表/代码块
        //   不再被 setContent 清空；此处仍切回权威最终 HTML，让清洗后的正文按 DOM 渲染。）
        // 完成后：先 cancel 编译器（清掉未触发的防抖 flush），再删 contentJson。
        // cancel 是关键：残留的 flushTimer 若晚于完成事件触发，会把截断的旧 JSON
        // 重新写回 contentJson，把编辑器重新打回空白（写完仍空白、需刷新的根因之一）。
        const compiler = mdCompilers.get(currentId)
        if (compiler) compiler.cancel()
        mdCompilers.delete(currentId)
        delete side.contentJson
        side.html = finalHtml
      }
        if (currentId) {
          // 创建一个深拷贝，确保我们在修改副本
          const tableData = documentInfoStore.tableData

          const node = findNodeRecursive(tableData, currentId);
          if (node) {
            // 设置加载状态为false
            node.status = 1;
            node.isLoading = false;
          }

          // 保存更新后的表格数据到store
          documentInfoStore.setTableData(tableData);
        }
    } else if(event.data.includes('event: full_complete')){
      // 无论单节点还是批量编写，收到完成事件即标记完成，避免 end 兜底误报"编写中断"
      completed = true
      isGenerating.value = false
      if(!flag){
        // 当连接完成时，找到对应的节点并清除连接引用
        const currentId = postData.current?.id;
        // 确保clientSides[currentId]存在后再设置isLoading
        if (currentId && documentInfoStore.clientSides[currentId]) {
          documentInfoStore.clientSides[currentId].isLoading = false
        }
        if (currentId) {
          // 创建一个深拷贝，确保我们在修改副本
          const tableData = documentInfoStore.tableData

          const node = findNodeRecursive(tableData, currentId);
          if (node) {
            // 设置加载状态为false
            node.status = 1;
            node.isLoading = false;
          }

          // 保存更新后的表格数据到store
          documentInfoStore.setTableData(tableData);
        }
      } else {
        loads && loads.close()
        isLoading.value = false
        isSeccess.value = true
      }
    //  sseClient.close();

    }
  })
  // 额度不足（后端 402）：关闭 loading、终止生成并引导购买套餐
const handleBillingRequired = (error: any) => {
    loads && loads.close();
    isLoading.value = false;
    isGenerating.value = false;
    if (sseClient) {
      sseClient.close();
      sseClient = null;
    }
    ElMessageBox.alert(error?.message || '剩余生成次数不足，请先购买套餐', '提示', {
      confirmButtonText: '去购买',
      showCancelButton: false,
      callback: () => router.push('/billing'),
    }).catch(() => {});
}
sseClient.on('billing_required', handleBillingRequired)
sseClient.on('error', (error) => {
    // 402 已由 billing_required 处理，不再重复抛通用错误提示
    if (error && (error as any).status === 402) return;
    console.error('SSE连接错误:', error);
    // 关闭全屏 loading，避免遮罩挡住错误提示
    loads && loads.close();
    isLoading.value = false;
    const msg = (error && error.message) || (error && error.data) || '编写失败，请重试';
    ElMessage({
      type: 'error',
      message: msg,
    });
    // 关闭连接
    sseClient.close();
    isGenerating.value = false;
  });
  // 流结束兜底：若未收到 full_complete 就被服务端断开，说明后端中途报错，给用户明确提示
  // 但用户主动暂停时(completed=false 且 userPaused=true)不报错,由 batch_paused 处理
  sseClient.on('end', () => {
    if (!completed && !userPaused.value) {
      loads && loads.close();
      isLoading.value = false;
      ElMessage({
        type: 'error',
        message: '编写中断：服务端未返回完成事件，请重试或查看后端日志',
      });
    }
  });
  // 返回SSE连接实例，以便保存到节点中
  return sseClient;
}

/**
 * 增量编译：将累积的 Markdown 全文解析为 ProseMirror JSON 并缓存。
 * 使用 IncrementalMarkdownCompiler 在结构边界处触发解析，避免 mid-token 错乱。
 */
const incrementCompileToJson = (chapterId: number, mdText: string) => {
  if (!mdText || !mdText.trim()) return

  // 获取或创建编译器
  let compiler = mdCompilers.get(chapterId)
  if (!compiler) {
    compiler = new IncrementalMarkdownCompiler({
      debounceMs: 50,
      onUpdate: (json, isComplete) => {
        // 更新 store 中的 contentJson，watcher 会自动同步到编辑器
        const prev = documentInfoStore.clientSides[chapterId]
        if (prev) {
          documentInfoStore.clientSides[chapterId] = { ...prev, contentJson: json }
        }
      },
    })
    mdCompilers.set(chapterId, compiler)
  }

  // 追加 chunk（累积全文）
  compiler.appendChunk(mdText)
}

const handleBx = (arr: any) => {
  // 首先找到对应的节点
   const tableData = documentInfoStore.tableData
  const node = findNodeRecursive(tableData, arr.id);
  if (node) {
    // 如果节点已有SSE连接，先关闭它
    if (node.sseConnection) {
      node.sseConnection.close();
    }
    
    // 设置加载状态为true
    node.isLoading = true;
   
    const l =  findRootDirectory(tableData, arr.id);
    // 创建新的SSE连接并赋值给节点
    node.sseConnection = writecontent({current: {...arr},data: l,task_id:documentInfoStore.task_id});
    // 触发表格重新渲染
    documentInfoStore.setTableData(tableData)
  }
}
// 保存弹框数据
const saveDialog = () => {
  ruleFormRef.value.validate((valid) => {
    if (valid) {
      // 验证通过
      // 同时更新title和catalogue_title字段，确保数据一致性
      currentData.value.title = ruleForm.title
      currentData.value.catalogue_title = ruleForm.title
      currentData.value.word_count = ruleForm.size
      currentData.value.task_id = currentData.value.task_id ? currentData.value.task_id: documentInfoStore.task_id
      
      // 更新documentInfoStore.tableData中对应的元素，确保双向绑定生效
      const updatedTableData = documentInfoStore.tableData.map(item => {
        if (item.id === currentData.value.id) {
          return currentData.value;
        }
        return item;
      });
      documentInfoStore.setTableData(updatedTableData);
      
      fileApi.UpdateObjZj(currentData.value).then(res=>{
      if(res.code==2000){
          ElMessage({
                  type: 'success',
                  message: '保存成功',
                })
         isEdit.value = false
        } else {
        
          ElMessage({
                  type: 'error',
                  message: res.msg,
                })
        }
      })
    }
  })
}
// 关闭弹框
const closeDialog = () => {
  isEdit.value = false
  // 逐个重置ruleForm的属性，保持响应式
  ruleForm.title = ''
  ruleForm.size = 100
  ruleForm.flag = 'size'
  // 重置currentData，避免保留旧的引用
  currentData.value = {}
  // 重置表单
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields()
  }
}
// 递归查找节点并更新其所有祖先节点的状态为1
const updateAncestorsStatus = (treeData: TreeNode[], targetId: number): boolean => {
  for (let i = 0; i < treeData.length; i++) {
    const node = treeData[i];
    
    // 如果找到了目标节点
    if (node.id === targetId) {
      return true;
    }
    
    // 如果有子节点，递归查找
    if (node.children && node.children.length > 0) {
      const foundInChildren = updateAncestorsStatus(node.children, targetId);
      // 如果在子节点中找到了目标节点，设置当前节点状态为1
      if (foundInChildren) {
        node.status = 1;
        return true;
      }
    }
  }
  return false;
};

// 查找所有没有children属性且status为1的节点，并更新它们的所有祖先节点
const updateAllAncestorsStatus = () => {
  if (!documentInfoStore || !documentInfoStore.tableData) {
    return;
  }
  
  // 首先收集所有没有children属性且status为1的节点ID
  const leafNodeIdsWithStatus1: number[] = [];
  
  const collectLeafNodesWithStatus1 = (nodes: TreeNode[]) => {
    nodes.forEach(node => {
      // 检查是否为没有children的节点且status为1
      if ((!node.children || node.children.length === 0) && node.status === 1) {
        leafNodeIdsWithStatus1.push(node.id);
      }
      
      // 递归检查子节点
      if (node.children && node.children.length > 0) {
        collectLeafNodesWithStatus1(node.children);
      }
    });
  };
  
  collectLeafNodesWithStatus1(documentInfoStore.tableData);
  
  // 对每个符合条件的节点，更新其所有祖先节点的状态为1
  leafNodeIdsWithStatus1.forEach(nodeId => {
    updateAncestorsStatus(documentInfoStore.tableData, nodeId);
  });
};

const sseConnt = function(){
  //${documentInfoStore.task_id}
  const sseFetchService = new SSEFetchService()
  sseFetchService.connect(getBaseURL() + `api/writecataloguefulljson/?task_id=${documentInfoStore.task_id}`, {})
  // 监听数据消息事件
  sseFetchService.on('message', (event) => {
    if(!event.data.includes('event: start')&&!event.data.includes('event: complete') ){
        load.close()
        const str = trimBeforeBracket(event.data)
        const res = JSON.parse(str)
        if(documentInfoStore.tableData.length==0){
        // 检查res.content是否存在且是数组
        if (res.content && Array.isArray(res.content)) {
          res.content.forEach((item:any)=>{
             documentInfoStore.tableData.push({...JSON.parse(item.catalog),index:item.index})
          })
        }
      }else{
        // 遍历dataArray[0].content中的每个元素
        // 检查res.content是否存在且是数组
        if (res.content && Array.isArray(res.content)) {
          res.content.forEach((newItem:any) => {
            // 检查rightList中是否存在chapter相同的元素
            const existingIndex = documentInfoStore.tableData.findIndex((item:any) => item.index === newItem.index);
            
            if (existingIndex !== -1) {
              // 如果存在相同chapter的元素，则替换为新数据
              documentInfoStore.tableData[existingIndex] = { ...documentInfoStore.tableData[existingIndex], ...JSON.parse(newItem.catalog) };
            } else {
              // 如果不存在，则添加到rightList中
              documentInfoStore.tableData.push({...JSON.parse(newItem.catalog),index:newItem.index});
            }
          });
        }
      }
     
    }else if (event.data.includes('event: complete')) {
      getcatainfo()
      tableData.value = documentInfoStore.tableData
      nextTick(()=>{
         isLoading.value = false
      })
      sseFetchService.close();
    }  
  });
  sseFetchService.on('error', (error) => {
    console.error('SSE连接错误:', error);
    // 处理错误，例如显示错误消息给用户
    ElMessage({
      type: 'error',
      message: 'SSE连接错误: ' + error.message,
    });
    isLoading.value = false
    // 可选：关闭连接
    sseFetchService.close();
  });
}
let load :any = null
// 获取路由信息
const route = useRoute()
const cataInfo = ref({})
const getcatainfo = function(){
   fileApi.getcatainfo(documentInfoStore.task_id).then(res => {
      if (res.code === 2000) {
        // 赋值给documentInfoStore.tableData
       cataInfo.value = res.data
      } else {
        ElMessage({
          type: 'error',
          message: res.msg || '获取数据失败'
        })
      }
     
    }).catch(error => {
      console.error('GetFourData接口调用失败:', error)
      ElMessage({
        type: 'error',
        message: '获取数据失败'
      })
    })
}
const tableData = ref([])
// 组件挂载后开始模拟进度更新
onMounted(() => {
  load = ElLoading.service({
    lock: true,
    target:'.loading-container',
    text: '正在生成目录，请勿离开当前页面',
    background: '#ffffff00',
  })
 
  // 判断是否存在路由id（注意括号：&& 优先级高于 ||，漏写会让 step=3 无 id 时也进入本分支，
  // 导致 GetFourData 拼出 ?task=undefined）
  const routeId = route.query.id
  if (routeId && (route.query.step=='2' || route.query.step=='3')) {
    documentInfoStore.task_id = route.query.id
    documentInfoStore.task_name = route.query.task_name
    isrewrite.value = route.query.step=='3'
     getcatainfo()
    // 存在路由id，调用GetFourData接口
    fileApi.GetFourData(routeId as string).then(res => {
      if (res.code === 2000) {
        // 赋值给documentInfoStore.tableData
        isLoading.value = false
        tableData.value = res.data || []
        documentInfoStore.setTableData(res.data || [])
      } else {
        ElMessage({
          type: 'error',
          message: res.msg || '获取数据失败'
        })
      }
      load.close()
    }).catch(error => {
      console.error('GetFourData接口调用失败:', error)
      ElMessage({
        type: 'error',
        message: '获取数据失败'
      })
      load.close()
    })
  } else {
    // 不存在路由id，调用sseConnt方法
    sseConnt()
  }
});

// 组件卸载时关闭所有SSE连接
onUnmounted(() => {
  // 递归关闭所有节点的SSE连接
  function closeAllSSEConnections(nodes: Item[]) {
    nodes.forEach(node => {
      if (node.sseConnection) {
        node.sseConnection.close();
        node.sseConnection.off('message');
        node.sseConnection = null;
      }
      
      if (node.children && node.children.length > 0) {
        closeAllSSEConnections(node.children);
      }
    });
  }
  
  closeAllSSEConnections(documentInfoStore.tableData);
});


// ===== 目录模式：商务模板区（Step 1） =====
import { getBusinessTemplates, insertTemplate, reorderTree, addCatalogueNode } from '../api';

const libraryMode = ref<'current' | 'all'>('current');
const templateSearch = ref('');
const templates = ref<any[]>([]);
const libraryId = computed(() => {
  // 任务关联资信库 id；documentInfoStore 未存时从 route.query.library 读取
  return (documentInfoStore as any).libraryId || (route.query.library as string) || '';
});

// 解析当前任务的资信库 id：优先用 store 已存值，否则拉一次 GetOneData，
// 任务 payload 的 company_name 字段存的是资信库 id（字符串），仅解析一次
const resolveLibraryId = async () => {
  const store = documentInfoStore as any;
  if (store.libraryId) return store.libraryId;
  if (!documentInfoStore.task_id) return '';
  try {
    const res: any = await fileApi.GetOneData(String(documentInfoStore.task_id));
    const data = res.data?.[0];
    if (res.code === 2000 && data && data.company_name != null) {
      store.libraryId = String(data.company_name);
      return store.libraryId;
    }
  } catch (e) {
    console.error('获取任务资信库失败', e);
  }
  return '';
};

// 按当前任务获取标书类型（0=技术标, 1=商务标, 2=技术和商务混合）。
// 每次进入目录模式都重新获取，避免 store 中残留上一任务的 bid_type
// 导致 isMixedBidType 判断错误（图例/徽章不显示）
const loadBidType = async () => {
  if (!documentInfoStore.task_id) return;
  try {
    const res: any = await fileApi.GetOneData(String(documentInfoStore.task_id));
    const data = res.data?.[0];
    if (res.code === 2000 && data && data.bid_type != null) {
      documentInfoStore.bid_type = Number(data.bid_type);
    }
  } catch (e) {
    console.error('获取任务标书类型失败', e);
  }
};

// 是否为混合模式（技术和商务）：此模式下需要显示商务标/技术标标识
const isMixedBidType = computed(() => documentInfoStore.bid_type === 2);

const loadTemplates = async () => {
  const params: any = { page: 1, limit: 200, name: templateSearch.value || undefined };
  if (libraryMode.value === 'current' && libraryId.value) params.library = libraryId.value;
  const res = await getBusinessTemplates(params);
  templates.value = res.data?.records ?? res.data ?? [];
};
const filteredTemplates = computed(() => {
  const kw = templateSearch.value.trim();
  if (!kw) return templates.value;
  return templates.value.filter(t => (t.name || '').includes(kw) || (t.description || '').includes(kw));
});

// 正在拖拽的模板 id：dragover 阶段浏览器不允许读 dataTransfer.getData，
// 需用组件级变量记录拖拽上下文，否则无法识别模板拖拽、drop 目标永远不会被设置
const draggingTemplateId = ref<number | null>(null);
const onTemplateDragStart = (e: DragEvent, tpl: any) => {
  e.dataTransfer!.setData('application/x-template-id', String(tpl.id));
  e.dataTransfer!.effectAllowed = 'copy';
  draggingTemplateId.value = tpl.id;
};
const previewVisible = ref(false);
const previewHtml = ref('');
const previewLoading = ref(false);
const previewTemplateName = ref('');
const previewTitle = computed(() =>
  previewTemplateName.value ? `模板预览 · ${previewTemplateName.value}` : '模板预览'
);
const openTemplatePreview = async (tpl: any) => {
  previewTemplateName.value = tpl.name || '';
  previewVisible.value = true;
  // 列表接口不含 content_html（性能考虑），预览需单独拉详情
  if (tpl.content_html) {
    previewHtml.value = tpl.content_html;
    return;
  }
  previewHtml.value = '';
  previewLoading.value = true;
  try {
    const res = await request({ url: `/api/credit/business_template/${tpl.id}/`, method: 'get' });
    previewHtml.value = res?.data?.content_html || res?.data?.content || '';
  } catch (e) {
    console.error('加载模板详情失败', e);
  } finally {
    previewLoading.value = false;
  }
};

watch([libraryMode, templateSearch], loadTemplates);
onMounted(async () => {
  await resolveLibraryId();
  loadBidType();
  loadTemplates();
});

// ===== 目录模式：目录树 el-tree 逻辑（Step 3） =====
const treeData = computed(() => documentInfoStore.tableData);
const treeRef = ref();
// default-expand-all 只对初始数据生效；树数据异步到达/刷新后需手动展开全部节点
const expandAllNodes = () => {
  const store = (treeRef.value as any)?.store;
  if (!store) return;
  Object.values(store.nodesMap).forEach((n: any) => {
    if (n.childNodes && n.childNodes.length) n.expanded = true;
  });
};
watch(treeData, () => nextTick(expandAllNodes));
const addNodeVisible = ref(false);
const addNodeTitle = ref('');
const addNodeParent = ref<any>(null);

const isLeaf = (row: any) => !row.children || row.children.length === 0;

const allowDrop = (_drag: any, drop: any, type: string) => {
  const isDropLeaf = !drop.childNodes || drop.childNodes.length === 0;
  if (type === 'inner' && isDropLeaf) return false;      // 叶子不嵌套
  if (type === 'inner' && drop.level >= 5) return false; // 层级上限5
  return true;
};

// 目录节点拖拽排序：el-tree 不会把拖拽变更就地写回 data prop，
// 需从内部 Node 树（store.root.childNodes）读取拖拽后的最新顺序再提交 reorder
const onNodeDrop = () => {
  const store = (treeRef.value as any)?.store;
  if (!store) return;
  const payload: any[] = [];
  const walk = (node: any, parentId: number | null) => {
    (node.childNodes || []).forEach((child: any, i: number) => {
      payload.push({ id: child.data.id, parent_id: parentId, sort_order: i });
      if (child.childNodes && child.childNodes.length) walk(child, child.data.id);
    });
  };
  walk(store.root, null);
  reorderTree({ nodes: payload }).then((res: any) => {
    if (res.code === 2000) { ElMessage.success('排序已保存'); refreshTree(); }
    else ElMessage.error(res.message || '排序保存失败');
  });
};

// 模板跨栏拖拽
const dropTarget = ref<{ id: number; position: string } | null>(null);
// 清除所有目录行的拖拽高亮
const clearDragHighlights = () => {
  document.querySelectorAll('.cat-node').forEach(el => (el as HTMLElement).style.boxShadow = '');
};
// 拖拽结束（drop 或放弃/取消）：清除残留高亮并复位 dropTarget
const onExternalDragEnd = () => {
  dropTarget.value = null;
  draggingTemplateId.value = null;
  clearDragHighlights();
};
const onExternalDragOver = (e: DragEvent) => {
  // 非模板拖拽（树内部节点排序）：不干预，交给 el-tree 自己处理
  if (draggingTemplateId.value == null) return;
  // 模板拖拽：捕获阶段先于 el-tree 节点处理器执行，阻止默认并截停，避免树把外部拖拽当内部拖动
  e.preventDefault();
  e.stopPropagation();
  e.dataTransfer!.dropEffect = 'copy';
  clearDragHighlights(); // 每轮 dragover 先清掉上一轮残留高亮，避免越拖越花
  const row = (e.target as HTMLElement).closest('[data-node-id]') as HTMLElement | null;
  if (!row) return;
  const id = Number(row.getAttribute('data-node-id'));
  const rect = row.getBoundingClientRect();
  const ratio = (e.clientY - rect.top) / rect.height;
  const node = findNodeRecursive(documentInfoStore.tableData, id);
  const isNodeLeaf = node ? isLeaf(node) : true;
  let position = 'after';
  if (ratio < 0.25) position = 'before';
  else if (ratio <= 0.75 && !isNodeLeaf) position = 'child';
  dropTarget.value = { id, position };
  row.style.boxShadow = position === 'child'
    ? 'inset 0 0 0 2px #409eff'
    : `0 ${position === 'before' ? -2 : 2}px 0 #409eff`;
};
const onNodeDragLeave = () => {
  clearDragHighlights();
};
const onExternalDrop = (e: DragEvent) => {
  if (draggingTemplateId.value == null) return; // 树内部节点拖放，不干预
  e.preventDefault();
  e.stopPropagation();
  const tplId = e.dataTransfer?.getData('application/x-template-id')
    || String(draggingTemplateId.value);
  if (!tplId || !dropTarget.value) return;
  insertTemplate({ template_id: Number(tplId), task_id: documentInfoStore.task_id,
                   target_id: dropTarget.value.id, position: dropTarget.value.position })
    .then((res: any) => {
      if (res.code === 2000) {
        ElMessage.success('模板已插入');
        refreshTree();
      } else ElMessage.error(res.message || '插入失败');
    }).finally(() => {
      dropTarget.value = null;
      onNodeDragLeave();
    });
};

// 新增章节/节点
const openAddNodeDialog = (parent: any) => {
  addNodeParent.value = parent;
  addNodeTitle.value = '';
  addNodeVisible.value = true;
};
const submitAddNode = () => {
  if (!addNodeTitle.value.trim()) return ElMessage.warning('请输入名称');
  addCatalogueNode({ task_id: documentInfoStore.task_id, title: addNodeTitle.value.trim(),
                     parent_id: addNodeParent.value?.id || null })
    .then((res: any) => {
      if (res.code === 2000) { ElMessage.success('新增成功'); addNodeVisible.value = false; refreshTree(); }
      else ElMessage.error(res.message || '新增失败');
    });
};

// 树编辑后统一刷新（重新拉 GetFourData）
const refreshTree = () => {
  if (!documentInfoStore.task_id) return
  fileApi.GetFourData(String(documentInfoStore.task_id)).then((res: any) => {
    if (res.code === 2000) documentInfoStore.setTableData(res.data || []);
  });
};

</script>

<style scoped lang="scss">
.loading-container {
  height: calc(100vh - 150px); /* 基于视口高度减去顶部导航栏高度 */
  width: 100%;
  margin: 20px auto;
  padding: 16px 24px;
  background-color: #fff;
  border-radius: 8px;
  position: relative;
}

/* ===== 顶部信息栏 ===== */
.four-header {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 12px 20px;
  margin-bottom: 14px;
  background: linear-gradient(90deg, #eff6ff 0%, #f7fbff 55%, #ffffff 100%);
  border: 1px solid #e4ecf7;
  border-radius: 10px;
}
.fh-task {
  display: flex;
  align-items: center;
  min-width: 0;
  max-width: 45%;
}
.fh-label {
  flex-shrink: 0;
  padding: 3px 10px;
  margin-right: 10px;
  font-size: 12px;
  color: #409eff;
  background: rgba(64, 158, 255, 0.1);
  border-radius: 999px;
}
.fh-name {
  font-size: 16px;
  font-weight: 600;
  color: #303133;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.fh-stats {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 4px 20px;
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
}
.fh-stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  line-height: 1.3;
}
.fh-stat-num {
  font-size: 18px;
  font-weight: 700;
  color: #409eff;
}
.fh-stat-label {
  font-size: 12px;
  color: #909399;
}
.fh-divider {
  width: 1px;
  height: 26px;
  background: #e4e7ed;
}
.fh-actions {
  margin-left: auto;
  display: flex;
  gap: 10px;
  flex-shrink: 0;
}

.demo-tabs {
  width: 100%;
}
.demo-tabs > .el-tabs__content {
  padding: 16px 0 0;
}
:deep(.demo-tabs .el-tabs__item) {
  font-size: 15px;
}
:deep(.demo-tabs .el-tabs__item.is-active) {
  font-weight: 600;
}
:deep(.el-table--border .el-table__cell){
  border-right: 0px;
}
:deep(.el-table .el-table__cell.is-right .cell){
  display: flex;
  align-items: center;
  gap: 15px;
}

/* ===== 目录模式 ===== */
.catalog-mode { display: flex; gap: 16px; height: calc(100vh - 330px); min-height: 420px; }

/* 面板通用头部 */
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
  padding: 10px 14px;
  border-bottom: 1px solid #ebeef5;
  background: #fafbfc;
  border-radius: 10px 10px 0 0;
}
.panel-title {
  position: relative;
  padding-left: 10px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.panel-title::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: #409eff;
}
.panel-sub { font-size: 12px; color: #a8abb2; }
/* 目录结构图例：商务标/技术标标识说明（混合模式时显示） */
.panel-legend {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: 8px;
  font-size: 12px;
  color: #606266;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.legend-item .cat-bid-type {
  width: 18px;
  height: 18px;
  font-size: 11px;
}

/* 左栏：商务模板 */
.template-panel {
  width: 320px;
  flex-shrink: 0;
  border: 1px solid #e4e7ed;
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  background: #fff;
  box-shadow: 0 2px 8px rgba(31, 45, 61, 0.05);
}
.tp-tools {
  display: flex;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px dashed #ebeef5;
}
.tp-list { flex: 1; overflow-y: auto; padding: 8px 10px; }
.tp-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  margin-bottom: 6px;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  background: #fff;
  cursor: grab;
  transition: all 0.2s;
}
.tp-item:hover {
  border-color: #c6e2ff;
  background: #f5f9ff;
  box-shadow: 0 2px 6px rgba(64, 158, 255, 0.12);
}
.tp-item:active { cursor: grabbing; }
.tp-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: #303133;
}

/* 右栏：目录树 */
.tree-panel {
  flex: 1;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  border: 1px solid #e4e7ed;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(31, 45, 61, 0.05);
}
.tree-panel > .el-tree {
  flex: 1;
  overflow: auto;
  padding: 8px 10px;
  background: transparent;
}
:deep(.el-tree-node__content) {
  height: auto;
  min-height: 40px;
  border-radius: 8px;
  transition: background-color 0.2s;
}
:deep(.el-tree-node__content:hover) { background-color: #f5f9ff; }
.cat-node {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 4px 8px 4px 0;
  border-radius: 6px;
}
.cat-title {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.cat-title.leaf {
  color: #606266;
  font-weight: 400;
}
/* 标书类型徽章：商务标(橙红) / 技术标(蓝)，混合模式时显示 */
.cat-bid-type {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  border-radius: 4px;
  color: #fff;
}
.cat-bid-type.business { background: #e6a23c; }
.cat-bid-type.technical { background: #409eff; }
/* 节点编写状态徽章 */
.cat-status {
  flex-shrink: 0;
  padding: 1px 8px;
  font-size: 12px;
  line-height: 18px;
  border-radius: 999px;
}
.cat-status.done { color: #67c23a; background: rgba(103, 194, 58, 0.1); }
.cat-status.todo { color: #909399; background: #f4f4f5; }
.cat-status.writing { color: #e6a23c; background: rgba(230, 162, 60, 0.1); }
/* 占位弹性元素：将字数输入与操作按钮推到右侧 */
.cat-spacer { flex: 1; }
.cat-node .el-input-number { width: 96px; flex-shrink: 0; }
.cat-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
/* 节点操作按钮：胶囊样式，区分操作类型 */
.cat-actions .el-button + .el-button { margin-left: 0; }
.act-btn {
  padding: 3px 10px !important;
  border-radius: 999px;
  font-size: 12px;
  background: #f4f4f5;
  color: #606266;
  transition: all 0.2s;
}
.act-btn:hover,
.act-btn:focus {
  background: #e2e6ea;
  color: #303133;
}
.act-btn--primary {
  background: rgba(64, 158, 255, 0.1);
  color: #409eff;
}
.act-btn--primary:hover,
.act-btn--primary:focus {
  background: #409eff;
  color: #fff;
}
.act-btn--danger {
  background: rgba(245, 108, 108, 0.1);
  color: #f56c6c;
}
.act-btn--danger:hover,
.act-btn--danger:focus {
  background: #f56c6c;
  color: #fff;
}
.act-btn--success {
  background: rgba(103, 194, 58, 0.12);
  color: #67c23a;
}
.act-btn--success:hover,
.act-btn--success:focus {
  background: #67c23a;
  color: #fff;
}

/* 滚动条美化 */
.tp-list::-webkit-scrollbar,
.tree-panel > .el-tree::-webkit-scrollbar { width: 6px; height: 6px; }
.tp-list::-webkit-scrollbar-thumb,
.tree-panel > .el-tree::-webkit-scrollbar-thumb {
  background: #dcdfe6;
  border-radius: 3px;
}
.tp-list::-webkit-scrollbar-thumb:hover,
.tree-panel > .el-tree::-webkit-scrollbar-thumb:hover { background: #c0c4cc; }

/* ===== 模板预览弹窗 ===== */
/* EP 2.5.5 传给 el-dialog 的 class 直接落在 .el-dialog 元素上 */
:deep(.el-dialog.tpl-preview-dialog) {
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 12px 40px rgba(0, 0, 0, 0.12);
}
:deep(.tpl-preview-dialog .el-dialog__header) {
  padding: 14px 20px;
  margin-right: 0;
  border-bottom: 1px solid #ebeef5;
  background: #f7f9fc;
}
:deep(.tpl-preview-dialog .el-dialog__title) {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}
:deep(.tpl-preview-dialog .el-dialog__body) {
  padding: 16px 22px;
  background: #fafbfc;
}

.md-preview-body { min-height: 220px; }

/* pandoc 输出的是无样式的纯语义标签（p/table/img...），排版全部在这里补；
   v-html 内容没有 scope 属性，嵌套选择器必须走 :deep() */
.md-preview {
  max-height: 70vh;
  overflow-y: auto;
  padding: 14px 18px;
  background: #fff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
  font-size: 14px;
  line-height: 1.9;
  color: #303133;
  word-break: break-word;

  &::-webkit-scrollbar { width: 6px; }
  &::-webkit-scrollbar-thumb { background: #dcdfe6; border-radius: 3px; }
  &::-webkit-scrollbar-thumb:hover { background: #c0c4cc; }
}
:deep(.md-preview > :first-child) { margin-top: 0; }
:deep(.md-preview > :last-child) { margin-bottom: 0; }
:deep(.md-preview) {
  h1, h2, h3, h4, h5, h6 {
    margin: 18px 0 10px;
    font-weight: 600;
    color: #1f2d3d;
    line-height: 1.4;
  }
  h1 { font-size: 20px; padding-bottom: 8px; border-bottom: 2px solid #ebeef5; }
  h2 { font-size: 17px; }
  h3 { font-size: 15px; }
  h4, h5, h6 { font-size: 14px; }

  p { margin: 0 0 10px; }
  strong { color: #1f2d3d; }
  a { color: #409eff; text-decoration: none; &:hover { text-decoration: underline; } }
  ul, ol { margin: 0 0 10px; padding-left: 24px; }
  li { margin: 2px 0; }

  img {
    max-width: 100%;
    height: auto;
    display: block;
    margin: 10px auto;
    border-radius: 4px;
  }

  blockquote {
    margin: 10px 0;
    padding: 8px 14px;
    border-left: 3px solid #d9ecff;
    background: #f5f9ff;
    color: #606266;
    border-radius: 0 4px 4px 0;
    p:last-child { margin-bottom: 0; }
  }

  hr { border: none; border-top: 1px solid #ebeef5; margin: 16px 0; }

  /* 商务模板主体多为 Word 表格，表格是预览观感的重点 */
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 12px 0;
    font-size: 13px;
    table-layout: fixed;

    th, td {
      border: 1px solid #dcdfe6;
      padding: 8px 10px;
      text-align: left;
      vertical-align: middle;
      overflow-wrap: break-word;
    }
    th {
      background: #f5f7fa;
      color: #1f2d3d;
      font-weight: 600;
    }
    tbody tr:nth-child(even) td { background: #fafcff; }
    tbody tr:hover td { background: #ecf5ff; }
    p { margin: 0; } /* 单元格内段落不吃额外下边距 */
  }

  code {
    padding: 2px 5px;
    background: #f5f7fa;
    border-radius: 3px;
    font-size: 13px;
    color: #c7254e;
  }
}
</style>
