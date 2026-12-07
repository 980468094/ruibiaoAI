<template>
  <el-row class="step4-mian">
    <el-col :span="10">
      <div style="margin-bottom:10px;">目录编写思路</div>
      <div class="bsbj">
        <div class="dh"  v-if="!isUpdata">
           <el-skeleton :rows="30" animated class="paddingR"/>
        </div>
        <div >
            <div v-for="(item,idx) in left" :key="idx" class="left-items">
              <div style="padding: 10px;">{{ item.index}}. {{ item.title}}</div>
              <div class="dh jzload"  v-if="item.isLoading">
                 <el-skeleton :rows="3" animated />
              </div>
              <div v-else style="height: 150px;">
                 <el-input
                    v-model="item.result"
                    :rows="6"
                    type="textarea"
                    placeholder="正在生成中........"
                  />
              </div>
            </div>
        </div>
      </div>
     </el-col>
    <el-col :span="14" style="padding-left:20px">
      <div style="margin-bottom:10px;">目录</div>
      <div class="bsbj">
         <div class="dh"  v-if="!isUpdataR">
            <el-skeleton :rows="30" animated class="paddingR"/>
          </div>
          <div >
            <div v-for="(item,idx) in rightList" :key="idx" style="padding: 0 10px;">
              <div class="spanR flex">
                <div>{{ item.title}}</div>
                <div class="icons flex">
                  <el-icon @click="openOperation(item,idx,true)"><Plus /></el-icon>
                  <el-icon @click="handleSort(item,idx,'up')"><Upload /></el-icon>
                  <el-icon @click="handleSort(item,idx, 'down')"><Download /></el-icon>
                  <el-icon style="color: #f67d7d;" @click="openDeleteFilled(item,idx)"><DeleteFilled /></el-icon>
                </div>
              </div>
              <!-- <div class="dh jzload"  v-if="item.isLoading">
                  <el-skeleton :rows="3" animated />
              </div> -->
               <div style="height: 150px;">
                 <el-input
                    v-model="item.catalog"
                    :rows="6"
                    :disabled="!disabled"
                    :maxlength="item.size"
                    show-word-limit
                    type="textarea"
                    placeholder="正在生成中........"
                  />
              </div>
            </div>
        </div>
      </div>
    
    </el-col>
  </el-row>
   <div style="position: fixed;top: 120px; right: 30px;">
      <el-button v-if="!generating && (left.length > 0 || rightList.length > 0)" @click="regenerateCatalogue">重新生成</el-button>
      <el-button type="primary" :disabled="generating" @click="step(1)" >上一步</el-button>
      <el-button type="primary" :disabled="generating || rightList.length === 0" @click="step(3)">下一步</el-button>
  </div>
  <el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;" :title="dialogData.title" v-model="dialogData.isVisible" width="40%" top="0" @close="closeDialog">
		<div >
		  <el-form
        ref="ruleFormRef"
        :model="ruleForm"
        :rules="rules"
        class="demo-ruleForm"
        :size="formSize"
        status-icon
        label-position="top"
      >
      <el-form-item label="章节名称" prop="title" >
        <el-input v-model="ruleForm.title" :disabled="!dialogData.flag"/>
      </el-form-item>
      <el-form-item label="章节页数" prop="page" v-if="!dialogData.flag">
        <el-alert type="info" show-icon :closable="false"> 
          <p>
            当前章节设置范围(6-218)，可通过手动添加子目录或目录优化中增加编写思路条数提高页数上限本章页数范围取决于子目录个数，每个子目录最少写500字，最多写4000字注意:表格和图片不计算在内
          </p>
        </el-alert>
        <span class="subtilte">生成全文约{{ruleForm.pages}}页，约{{ruleForm.pages*700}}字，系统可能会根据项目内容对页数进行调整。</span>
        <el-slider @input="onInput" style="width: 100%;margin-left:8px;" v-model="ruleForm.pages" :max="218" :min="6" :show-tooltip="false"/>

      </el-form-item>
     <el-form-item label="章节层级设置" v-if="!dialogData.flag">
        <span class="subtilte">设置当前章节的层级(支持1-5级)</span>
        <el-select v-model="ruleForm.level" placeholder="please select your zone">
          <el-option label="1" value="1" />
          <el-option label="2" value="2" />
          <el-option label="3" value="3" />
          <el-option label="4" value="4" />
          <el-option label="5" value="5" />
        </el-select>
      </el-form-item>
      <el-form-item label="章节目录" prop="content" v-if="dialogData.flag">
        <el-input
            v-model="ruleForm.content"
            :rows="6"
            contenteditable="true"
            maxlength="20000"
            show-word-limit
            type="textarea"
            placeholder="新增或修改目录时请按照下面格式添加，否则可能出现目录解析失败问题：
1. 绪论
1.1 背景及意义
1.1.1 背景
1.1.2 意义
1.2 国内外研究现状
1.2.1 国内现状
1.2.2 国外现状"
          />

      </el-form-item>
    </el-form>
		</div>
		<template #footer>
		<span class="dialog-footer">
			<el-button @click="closeDialog(ruleForm)">取消</el-button>
			<el-button type="primary" @click="saveDialog(ruleForm)">
			确定
			</el-button>
		</span>
		</template>
	</el-dialog>
</template>

<script setup lang="ts">
import { onMounted,ref, reactive,onUnmounted, h } from 'vue';
import type { FormInstance, FormRules } from 'element-plus'
import { ElMessageBox,ElMessage,ElNotification } from 'element-plus'
import { SSEFetchService  } from '/@/utils/sseService';
import { getBaseURL } from '/@/utils/baseUrl';
import * as fileApi from '../api';
import { documentInfo } from '/@/stores/documentSetInfo'
const documentInfoStore = documentInfo()
// documentInfoStore.task_id = 44
const emit = defineEmits(['nextStep']);

// 防抖函数实现
const debounce = (func: Function, delay: number) => {
  let timeoutId: ReturnType<typeof setTimeout>;
  return function (...args: any[]) {
    clearTimeout(timeoutId);
    timeoutId = setTimeout(() => func.apply(this, args), delay);
  };
};

// 原始step函数逻辑
const stepLogic = function(id:number){
  if(id==3){
    rightList.value.forEach((t:any,i:number)=>{
          t.index = i+ 1
    })
    //documentInfoStore.task_id
  fileApi.AddObjThtree({task: documentInfoStore.task_id,content:rightList.value}).then((res) => {
    if(res.code==2000){
      ElMessage({
        type: 'success',
        message: '保存成功',
      })
      emit('nextStep',id)
    } else {
    
       ElMessage({
              type: 'error',
              message: res.msg,
            })
    }
  })
    // documentInfoStore.rightList = [...rightList.value]

  } else {
     emit('nextStep',id)
  }
};

// 直接实现防抖函数，避免Vue 3响应式系统的影响
let timeoutId = null;
const step = function(id:number) {
  if (timeoutId) {
    clearTimeout(timeoutId);
  }
  timeoutId = setTimeout(() => {
    stepLogic(id);
  }, 300); // 300毫秒的防抖延迟
}
// const editor = ref(null)
// editor.value.contentEditable = true;
const isUpdata = ref(false)
const isUpdataR = ref(false)
const dialogData = ref({})
const disabled = ref(false)
// 目录思路/目录三段 SSE 生成链路是否进行中：进行中禁用上一步/下一步，
// 完成或失败后恢复，避免失败时用户被困在第三步出不去
const generating = ref(false)
interface RuleForm { 
  title: String,
  isLoading: Boolean,
  pages: Number,
  level:  String,
  content: String
}
const labelPosition = 'top'
const formSize = ref('default')
const ruleFormRef = ref<FormInstance>()
let ruleForm = ref<RuleForm>({
    title: '',
    isLoading: true,
    pages: 8,
    level: '',
    content: ''
  
})
const rules = reactive<FormRules<RuleForm>>({
  title: [
    { required: true, message: '章节名称不能为空', trigger: 'blur' },
  ],
  content: [
    { required: true, message: '目录章节思路不能为空', trigger: 'blur' },
  ],
  pages: [
   { min: 1, message: '章节页数不能小于1', trigger: 'blur' },
  ]
})
const  trimBeforeBracket = (str) => {
  // 匹配第一个 [ 或 { 及其后面的所有字符
  const match = str.match(/([\[{].*)/);
  // 如果匹配到则返回匹配结果，否则返回原字符串
  return match ? match[1] : str;
} 
//  isUpdataR.value = true
let rightList = ref([])
// let r = ref({})
// const  l = [
//   {
//   id: 1,
//     title: 'ces',
//     pages: 40,
//     level: '1',
//     isLoading: false,
//     result: 'ces'
//   }
// ]
// disabled.value = false
// rightList.value = l
// 右边章节生成
const writeCatalogueFull = function(){
  const writecataloguefull = new SSEFetchService()
    //  writecataloguefull.connect(getBaseURL() + `writecataloguefull/?rewrite_flag=true&task_id=${29}`, {})

    writecataloguefull.connect(getBaseURL() + `api/writecataloguefull/?rewrite_flag=true&task_id=${documentInfoStore.task_id}`, {})
   writecataloguefull.on('message', (event) => {
      if(event.data.includes('event: error')){
        generating.value = false
        disabled.value = true
        ElMessage({
          type: 'error',
          message: '目录编写失败,请重新生成任务',
        })
        return
      }
    if(!event.data.includes('event: start')&&!event.data.includes('event: complete')&&!event.data.includes('event: full_complete') ){
      const str = trimBeforeBracket(event.data)
      // 纯状态事件（data 非 JSON，如 "所有内容处理完成"）不应 JSON.parse，跳过
      if (!str || (str[0] !== '{' && str[0] !== '[')) return;
      const res = JSON.parse(str)
      const dataArray = Array.isArray(res) ? res : [res];
      // stage_start 等状态事件是 {stage/message}，没有 content 数组；
      // 此处抛错会中断 sseService 同一批事件（含携带目录的 question_starting），导致目录空白
      const newContent = dataArray[0]?.content;
      if (!Array.isArray(newContent)) return;
      if(rightList.value.length==0){
        isUpdataR.value = true
        rightList.value = [...newContent]
      }else{
        // 遍历newContent中的每个元素
        newContent.forEach((newItem:any) => {
          // 检查rightList中是否存在chapter相同的元素
          const existingIndex = rightList.value.findIndex((item:any) => item.index === newItem.index);
          
          if (existingIndex !== -1) {
            // 如果存在相同chapter的元素，则替换为新数据
            rightList.value[existingIndex].catalog += newItem.catalog
          } else {
            // 如果不存在，则添加到rightList中
            rightList.value.push(newItem);
          }
        });
      }
        // console.log(r.value)
        // rightList.value = Object.entries(r.value)
        // console.log(rightList.value)
      // } else {
      //   rightList.value.forEach(r=>{
      //       dataArray.forEach(item=>{
      //       if(item.chapter==r.chapter){
      //         r.result =  item.result.replace(/#/g, '')
      //         r.isLoading = item.result === ''
      //       }
      //     })
      //   })
      // }
       
    } else if(event.data.includes('event: complete')){
      // 只有左侧目录编写思路全部完成时才提示"目录编写完成"，避免思路还在生成就提示完成
      const leftAllDone = left.value.every(r => !r.isLoading)
      if (leftAllDone) {
        ElNotification({
          title: '',
          message: h('i', { style: 'color: teal' }, '目录编写完成'),
        })
      }
      // 无论思路是否全部完成都要结束生成状态并解锁编辑，否则按钮永久禁用
      generating.value = false
      disabled.value = true
      writecataloguefull.close();
    }
  })
  writecataloguefull.on('error', (error) => {
    console.error('SSE连接错误:', error);
    // 处理错误，例如显示错误消息给用户
    ElMessage({
      type: 'error',
      message: 'SSE连接错误: ' + error.message,
    });
    generating.value = false
    disabled.value = true
    // 可选：关闭连接
    writecataloguefull.close();
  });
}
onUnmounted(()=>{
 
})
// 左边章节内容
const sseWritecatalougedetail = function(){
  const detail = new SSEFetchService()

  detail.connect(getBaseURL() + `api/writecatalougedetail/?file_id=${documentInfoStore.file_id}&task_id=${documentInfoStore.task_id}`, {})
  detail.on('message', (event) => {
    // console.log(event)
    if (event.data.includes('event: error')) {
      // 思路生成失败：结束生成状态并解锁按钮，避免链路中断后用户被困在本步
      generating.value = false
      disabled.value = true
      ElMessage({
        type: 'error',
        message: '目录思路生成失败，请重新生成',
      })
      detail.close();
      return;
    }
    if(!event.data.includes('event: start')&&!event.data.includes('event: complete')&&!event.data.includes('event: full_complete') ){
      const str = trimBeforeBracket(event.data)
      // 纯状态事件（data 非 JSON）跳过，避免 JSON.parse 崩
      if (!str || (str[0] !== '{' && str[0] !== '[')) return;
      const res = JSON.parse(str)
      // console.log('解析成功的SSE数据:', res);
      const dataArray = Array.isArray(res) ? res : [res];
      // left.value = []
        left.value.forEach(r=>{
          dataArray.forEach(item=>{
          if(item.name==r.index){
            // 只处理带 result 的内容事件（跳过 question_start 等仅含 name/title 的元事件）
            if (item.result === undefined || item.result === null) return;
            r.result = r.result ? r.result + item.result : item.result
            if (item.result !== '') {
              r.isLoading = false
            }
          }
        })
      })
    } else if(event.data.includes('event: complete')){
      left.value.forEach(r => { r.isLoading = false })
      writeCatalogueFull()
      detail.close();
    }
  })
  detail.on('error', () => {
    generating.value = false
    disabled.value = true
    ElMessage({
      type: 'error',
      message: '目录思路生成失败，请重新生成',
    });
    detail.close();
  });
}
const left = ref([])
// 左边章节标题
const sseConnt = function(){
  const sseFetchService = new SSEFetchService()
  //  sseFetchService.connect(getBaseURL() + `writecatalogue/?file_id=${22}&task_id=${7}`, {})

  sseFetchService.connect(getBaseURL() + `api/writecatalogue/?file_id=${documentInfoStore.file_id}&task_id=${documentInfoStore.task_id}`, {})
  // 监听数据消息事件
  sseFetchService.on('message', (event) => {
    
    if (event.data.includes('event: error')) {
      let errorMsg = '目录生成失败，请稍后重试';
      try {
        const str = trimBeforeBracket(event.data)
        const res = JSON.parse(str)
        if (res && res.message) {
          errorMsg = res.message;
        }
      } catch (e) {
        // 解析失败时使用默认错误信息
      }
      ElMessage({
        type: 'error',
        message: errorMsg,
      })
      generating.value = false
      sseFetchService.close();
      return;
    }
    if(!event.data.includes('event: start')&&!event.data.includes('event: complete')&&event.data.includes('result')){
    
        const str = trimBeforeBracket(event.data)
        const res = JSON.parse(str)

        // 确保res是数组
        const dataArray = Array.isArray(res) ? res : [res];
       left.value = []
       isUpdata.value = true
       dataArray.forEach(item=>{
        left.value.push({...item.result, result: '', isLoading: true})
       })

    } else if (event.data.includes('event: complete')) {
        sseFetchService.close();
        // 调用编写目录详情接口
         sseWritecatalougedetail()
    }
  });
  sseFetchService.on('error', (error) => {
    console.error('SSE连接错误:', error);
    ElMessage({
      type: 'error',
      message: '目录生成失败，请稍后重试',
    });
    generating.value = false
    sseFetchService.close();
  });
}
// 章节设置
const openOperation = function(res: any,index:number,flag:Boolean){
  dialogData.value = {
    isVisible: true,
    current: index,
    title: flag ? '添加统计章节' : "章节页数设置",
    res: {...res},
    level: '1',
    flag: flag
  }
  if(!flag) ruleForm.value = res as RuleForm 

}

// 删除
const openDeleteFilled = function(res:any,index:number){
   ElMessageBox.confirm(
    '该章节以及其下的子章节也将一并删除，确认删除吗?',
    '删除章节',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    }
  )
    .then(() => {
      rightList.value.splice(index,1)
      ElMessage({
        type: 'success',
        message: '删除成功',
      })
    })
    .catch(() => {
      ElMessage({
        type: 'info',
        message: '取消删除',
      })
    })

}
//上移/下移（同步重排右目录与左思路，重新编号并重写 catalog 行首章节号）
let sortDisable = ref(false);
const handleSort = function(res:any,select:number,type:string){
	if (sortDisable.value) return;
	sortDisable.value = true;
	try {
		const list = rightList.value;
		const target = type === 'up' ? select - 1 : select + 1;
		if (target < 0 || target >= list.length) return;

		// 记录被移动章节标题，用于同步左面板
		const movedTitle = list[select].title;

		// 移动右面板
		const item = list.splice(select, 1)[0];
		list.splice(target, 0, item);

		// 同步左面板（目录思路，按标题找到对应章节移动到相同位置）
		const leftItem = left.value.find((l:any) => l.title === movedTitle);
		if (leftItem) {
			const leftIdx = left.value.indexOf(leftItem);
			const li = left.value.splice(leftIdx, 1)[0];
			left.value.splice(target, 0, li);
		}

		// 重新编号（index = 位置 + 1），并重写右面板 catalog 的行首章节号
		const renumber = (arr:any[]) => {
			arr.forEach((it:any, i:number) => {
				const newIdx = i + 1;
				const oldIdx = it.index;
				it.index = newIdx;
				if (it.catalog && oldIdx !== newIdx) {
					const re = new RegExp('^' + oldIdx + '([.\\s])');
					it.catalog = it.catalog.split('\n').map((line:string) =>
						line.replace(re, newIdx + '$1')
					).join('\n');
				}
			});
		};
		renumber(rightList.value);
		renumber(left.value);
	} finally {
		sortDisable.value = false;
	}
}
//刷新
const openRefresh = function(res:any,index:number){}
//关闭弹框
const closeDialog = () => {

  dialogData.value.isVisible = false
  ruleForm.value = {
      title: '',
      isLoading: true,
      pages: 8,
      level: '',
      content: ''
    } as RuleForm
  ruleFormRef.value.resetFields()
}
   


const saveDialog = () => {
  ruleFormRef.value.validate((valid) => {
    if (valid) {
      // 验证通过
      if(dialogData.value.flag){
         const item = {
            title: ruleForm.value.title,
            pages: 8,
            level: 1,
            catalog: ruleForm.value.content
         }
         rightList.value.splice(dialogData.value.current+1,0,{...item})
      } else {
         rightList.value[dialogData.value.current] =  {...ruleForm.value}
      }
      dialogData.value.isVisible = false
    }
  })
}
// 挂载时优先回显库里已生成的目录（思路在 TaskCatalogueSummary.results，
// 目录在 TaskCatalogueStr）。组件重新挂载（刷新页面、从任务列表重进）时若
// 直接走生成链路，writecatalogue 默认 is_regenerate=true 会先清库再重跑 LLM，
// 已生成内容全部丢失——所以先回显，仅在无数据时才自动生成；
// 重新生成必须经"重新生成"按钮确认。
// 返回 true 表示已回显，无需再走生成链路。
const loadSavedCatalogue = async function(): Promise<boolean> {
  const taskId = documentInfoStore.task_id
  if (!taskId) return false
  try {
    const res = await fileApi.getCatalogueSaved(taskId)
    if (res.code != 2000 || !res.data) return false
    const ideas = Array.isArray(res.data.ideas) ? res.data.ideas : []
    const catalog = Array.isArray(res.data.catalog) ? res.data.catalog : []
    if (ideas.length === 0 && catalog.length === 0) return false
    left.value = ideas.map((it: any) => ({
      index: it.index,
      title: it.title,
      result: it.results || '',
      isLoading: false,
    }))
    isUpdata.value = true
    if (catalog.length > 0) {
      rightList.value = catalog.map((it: any) => ({
        index: it.index,
        title: it.title,
        catalog: it.catalog || '',
      }))
      isUpdataR.value = true
    }
    disabled.value = true
    return true
  } catch {
    // 接口异常（含拦截器对非2000的 reject）时退回自动生成，行为与旧版一致
    return false
  }
}

// 重新生成：显式确认后清空面板并重走生成链路（writecatalogue 默认清库重建）
const regenerateCatalogue = function(){
  ElMessageBox.confirm(
    '重新生成将覆盖当前目录编写思路和目录内容，确定继续吗？',
    '重新生成目录',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning',
    }
  ).then(() => {
    left.value = []
    rightList.value = []
    isUpdata.value = false
    isUpdataR.value = false
    disabled.value = false
    generating.value = true
    sseConnt()
  }).catch(() => {})
}

onMounted(async () => {
  const loaded = await loadSavedCatalogue()
  if (!loaded) {
    generating.value = true
    sseConnt()
  }
});
</script>

<style scoped lang="scss">
.step4-mian{
  height: calc(100vh - 150px);
  overflow: hidden;
  padding: 20px 10px 20px 20px;
  // overflow-x: hidden;
  width: 100%;
  margin-top:20px;
  .left-items{
    padding: 0 10px; 
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
    border-radius: 5px;
  }
  .paddingR{
    padding-right: 20px!important;
  }
  .jzload{
    height: 150px;
    overflow-y: scroll;
    padding: 0 10px;
  }
  .pageSize{
    cursor:progress;
    padding-right: 10px;
    color: #333;
  }
  .spanR{
    padding: 10px;
    justify-content: space-between;
  }
}
  
  @keyframes pulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.4; }
  }
  .bsbj{
    width: 100%;
    height: calc(100vh - 180px);
    overflow-y: scroll;
   
  }
  .dh {
    animation: pulse 2s cubic-bezier(0.4,0,0.6,1) infinite;
  }

.icons {
  cursor: pointer;
  gap: 5px;
  align-items: center;

  .num{
    color:#000;
    font-weight: 400px;
  }
}
:deep(.el-textarea__inner){
  font-family: emoji!important;
}
</style>
