<template>
  <div class="stpe1">
    <h1>标书标题<span style="color: red;">*</span></h1>
    <div class="sub-box">
      <el-input
        v-model="params.bid_name"
        style="width: 100%;"
        maxlength="100"
        placeholder="请输入标书名称"
        show-word-limit
        type="text"
      />
    </div>
    <div class="flex" style="gap:10px;flex-direction: column;">
      <div>
        <h1>标书类型<span style="color: red;">*</span></h1>
        <div style="margin: 20px 0;">
          <el-radio-group v-model="params.bid_type" size="large">
              <el-radio label="技术标" :value="0"/>
              <el-radio label="商务标" :value="1"/>
              <el-radio label="技术和商务" :value="2"/>
            </el-radio-group>
        </div>
      </div>
    </div>
    <template v-if="params.bid_type !== 1">
      <h1>预设标书页数<span class="subtilte">生成全文约{{params.write_words }}页，{{ fontNumWan }}万字，系统可能会根据项目内容对页数进行调整。</span></h1>
      <div class="sub-box" style="padding: 10px 30px 30px 10px;">
        <el-slider style="width: 100%;margin-left:8px;" v-model="params.write_words" :max="1600" :show-tooltip="false" :marks="sliderMarks" />
      </div>
    </template>
    <div class="flex" style="gap:10px;flex-direction: column;">
      <div>
         <h1>标书封面</h1>
          <div class="writing-style">
            <div v-for="(item,index) in fmLists" :key="index" :class=" `${item.ischeck ? ' weiting-ischeck writing-items' :'writing-items'} `" @click="writingChoose(item, index,'f')">
                <img class="img-tp" :src="item.img" />
                <div class="img-icon"><img :src="icon" @click.stop="imageView(item)" /></div>
                <div>{{ item.name }}</div>
              </div>
          </div>
      </div>
      <div>
         <h1>标书排版</h1>
          <div class="writing-style">
            <div v-for="(item,index) in bsbsList" :key="index" :class=" `${item.ischeck ? ' weiting-ischeck writing-items' :'writing-items'} `" @click="writingChoose(item, index,'b')">
                <img class="img-tp" :src="item.img" />
                <div class="img-icon"><img :src="icon" @click.stop="imageView(item)" /></div>
                <div>{{ item.name }}</div>
              </div>
          </div>
      </div>
    </div>
   
    <avatarSelector v-model="selectImgVisible" :imgUrl="imgUrl" :title="title" ref="avatarSelectorRef" @viewImg="viewImg"></avatarSelector>
    <!-- <h1>标书版式<span class="subtilte">定制属于你的专属标书写作风格</span></h1>
        <div style="width: 100%;height: 200px;margin-top: 20px;">
          <scrollCards v-model="params.bid_layout" @changePb="changePb"></scrollCards> 
        </div> -->

  
   
    <!-- 写作资源：2×2 卡片网格 -->
    <div class="resource-grid">
      <div class="resource-card">
        <h1>企业知识库<span class="subtilte">撰写标书，自动匹配相关资料内容，内容更有针对性</span></h1>
        <stepUploads ref="knowledges_name_company " :fileList="params.knowledges_name_company " title="企业知识库" type="knowledges_name_company" @getData="getData11"/>
      </div>
      <div class="resource-card">
        <h1>个人知识库<span class="subtilte">撰写标书，自动匹配相关资料内容，内容更有针对性</span></h1>
        <stepUploads ref="knowledges_name_person" :fileList="params.knowledges_name_person" title="个人知识库" type="knowledges_name_person" @getData="getData11"/>
      </div>
      <div class="resource-card">
        <h1>企业资信库<span class="subtilte">写作时自动引用企业资质、业绩等资信材料</span></h1>
        <stepUploads ref="company_name" :fileList="[params.company_name]" title="企业资信库" type="company_name" @getData="getData11"/>
      </div>
      <div class="resource-card">
        <h1>图库<span class="subtilte">选择图片插入标书正文</span></h1>
        <stepUploads ref="picture_id" :fileList="params.picture_id" title="图库" type="picture_id" @getData="getData11"/>
      </div>
    </div>
    <!-- 标书版式 -->
   
    <div class="pb-btn">
      <div v-for="(item,index) in btnList" :key="index" class="pb-btn-item">
        <h2 style="padding: 10px 0;">{{ item.title }} <span class="subtilte">{{ item.subTitle }}</span></h2>
        <div v-for="(temp,idx) in item.choose" :key="idx">

        </div>
         <el-radio-group v-model="params[item.flag]" size="large">
            <el-radio-button v-for="(temp,idx) in item.choose" :key="idx" :label="temp.title" :value="temp.key"/>
          </el-radio-group>
      </div>
    </div>
     <!-- 标书封面 -->
     
  </div>
  <div style="position: fixed;bottom: 30px; left: calc(50% + 80px);">
     <el-popover
        :visible="!validate"
        placement="bottom"
        title=""
        :content="content"
      >
        <template #reference>
          <el-button type="primary"	@click="nextStep">下一步</el-button>
        </template>
      </el-popover>
  </div>
</template>

<script setup lang="ts">
import { ref, nextTick, reactive, defineAsyncComponent, watch, onMounted, computed } from 'vue';
import createCrudOptions from './stpeone.ts'
import icon from '/@/assets/img/documentSet/preview-icon.png'
import { ElMessageBox,ElMessage } from 'element-plus'
import * as fileApi from '../api';
import { documentInfo } from '/@/stores/documentSetInfo'
import { useLoginModal } from '/@/stores/loginModal'
import { estimateWordCount } from '/@/utils/wordCount'
const documentInfoStore = documentInfo()
const loginModal = useLoginModal()

const emit = defineEmits(['nextStep',]);

const stepUploads = defineAsyncComponent(() => import('/@/components/stepUpload/index.vue'));

const avatarSelector = defineAsyncComponent(() => import('/@/components/pictureView/index.vue'));
const scrollCards = defineAsyncComponent(() => import('/@/components/scrollCards/index.vue'));

import { useRoute } from 'vue-router'

const route = useRoute()

const props = defineProps({
  currentStep: {
		type: Number,
	},
})
const validate = ref(false)
const content = ref('请填写标书标题')
const crudOptions = new createCrudOptions()
const config = reactive(crudOptions.stpeOneOption)
const { params, btnList ,fmLists,bsbsList} = config
const onInput = (value: number) => crudOptions.handleInput(value)

// 定义滑块标记
const sliderMarks = {
  0: '0',
  100: '100',
  200: '200',
  300: '300',
  400: '400',
  500: '500',
  600: '600',
  700: '700',
  800: '800',
  900: '900',
  1000: '1000',
  1100: '1100',
  1200: '1200',
  1300: '1300',
  1400: '1400',
  1500: '1500',
  1600: '1600'
}

// params.fontNum 仍是「万字」单位的数值，保持既有模板绑定语义
const fontNumWan = computed(() => Number(params.fontNum || 0).toFixed(2))

watch(params, (newVal) => {
  // 自动计算字数：随排版设置联动（与后端 word_budget.words_per_page 同口径）
  // 旧公式 write_words / 40 * 2.64 是写死的 660 字/页，与后端实际分配对不上
  params.fontNum = estimateWordCount(
    newVal.write_words,
    newVal.bid_layout,
    newVal.bid_table,
    newVal.bid_flow,
  ) / 10000

  // 表单验证 - 添加空值检查避免null.length错误
  if(newVal.bid_name!=''){
    validate.value = true
  } else {
    validate.value = false
    content.value =  '请填写标书标题'
  }
}, { deep: true, immediate: true })

let selectImgVisible = ref(false); // 是否显示
let imgUrl = ref('') // 显示图片地址
let title = ref('')  // 标题


const imageView = function(res: any){
  selectImgVisible.value = true
  imgUrl.value = res.img
  title.value = res.desc  
}
const viewImg = function(){
  selectImgVisible.value = false
}
// 
const writingChoose = function(res: any,idx: number, flag:string){
    if(flag=='f'){
    params.bid_cover = res.key
    nextTick(()=>{
      fmLists.forEach((item: any,index: number)=>{
        if(index === idx){
          item.ischeck = true
        }else{
          item.ischeck = false
        }
      })
     })
  } else {
    params.bid_layout = res.key
    nextTick(()=>{
      bsbsList.forEach((item: any,index: number)=>{
        if(index === idx){
          item.ischeck = true
        }else{
          item.ischeck = false
        }
      })
     })
  }
 
}
/* 标书排版 */
// const changePb = function(key: string){
//   params.bid_layout = key
// }
// 防抖
const fd = ref(false)
// 本次会话内本组件创建的任务 id：新建流程 URL 上没有 id（不写回路由，避免
// 触发 add.vue 的步骤重置）。「上一步」回到本页再点「下一步」时必须更新该
// 任务而不是再 AddObj 新建一个——否则解析结果挂在旧任务上，第三步按新任务
// id 查不到解析结果，报「招标文件解析缺少…的有效结果」。
const createdTaskId = ref<number | null>(null)
// 从菜单/任务列表导航回来时清掉，防止把新表单误更新到上一个任务上
watch(() => route.fullPath, () => { createdTaskId.value = null })
/*      标书版式             */
const nextStep = function(){
  // 点「下一步」生成标书才提示登录（匿名弹窗，已登录放行）
  if (!loginModal.requireLogin()) return;
  // 表单验证
  if(!validate.value){
    ElMessage({
      type: 'warning',
      message: content.value,
    })
    return
  }
  if(!fd.value){
    fd.value = true
    const existId = route.query.id || createdTaskId.value
    const r = existId && documentInfoStore.task_id ? 'updatOneObj' : 'AddObj'
    // updatOneObj 的 URL 依赖 obj.id，路由 id 与本会话创建的 id 都要带上
    const payload = r === 'updatOneObj' ? { ...params, id: existId } : params
    fileApi[r](payload).then((res) => {
    if(res.code==2000){
       ElMessage({
              type: 'success',
              message: '保存成功',
            })

      createdTaskId.value = res.data.id || existId
      documentInfoStore.task_id = res.data.id
      documentInfoStore.task_name = params.bid_name
      documentInfoStore.bid_type = params.bid_type
      fd.value = false

       emit('nextStep',1,res.data.id)
    } else {
      fd.value = false
      message.error(res.msg)
       ElMessage({
              type: 'error',
              message: res.msg,
            })
    }
  
  }).catch(error => {
    fd.value = false
    ElMessage({
              type: 'error',
              message: error,
            })
  })
  }
 
  // 调用AddObj接口并传递params参数
  
}

const getData11 = function(res:any){
  if(res.type=='company_name'){
    // 资信库为单选，子组件清空后会回传空数组，需归一化为 null，
    // 避免把数组提交给后端 CharField 导致"下一步"校验报错
    const choose = res.choose
    const libId = Array.isArray(choose) ? (choose.length ? choose[0] : null) : (choose || null)
    params.company_id = libId
  } else {
    params[res.type] = res.choose
  }
}
const getForm = function(){
  
   fileApi.GetOneData(route.query.id).then((res) => {
    if(res.code==2000){
      // 正确的方式：使用Object.assign更新params对象的内容
      // 而不是直接重新赋值整个params变量
      const data = res.data[0];
      if(data){
        // 清空params现有属性
        Object.keys(params).forEach(key => {
          delete params[key];
        });
        // 使用Object.assign将新数据合并到params中
        Object.assign(params, data);
        // 资信库：优先使用 company_id，回退到旧的 company_name（兼容历史数据）
        params.company_id = params.company_id || (params.company_name ? Number(params.company_name) : null)
        
        // 触发一次数据变更检测，确保视图更新
        nextTick(() => {
        });
      }
    } else {
    
      // message变量未定义，使用ElMessage
      ElMessage({
              type: 'error',
              message: res.msg || '获取数据失败',
            })
    }
  
  }).catch(error => {
    ElMessage({
              type: 'error',
              message: error.message || '网络错误',
            })
  })
  
}
onMounted(()=>{
  if(route.query.id){
	   getForm()
     documentInfoStore.task_id = route.query.id
  }
})
</script>

<style scoped lang="scss">
.stpe1{
  padding: 20px;
  h1{
    color: #000;
    font-size: 16px;
    font-weight: 500;
  }
  .subtilte{
    color: #999;
    font-size: 12px;
    padding-left: 10px;
  }
  .sub-box{
    width: 100%;
    padding:20px 0;
    border-bottom: 1px solid #99999940;
    margin-bottom: 20px;
  }
  .writing-style{
    display: flex;
    flex-wrap: wrap;
    gap: 24px;
    padding: 20px 0px;
    .bs-items:hover {
      transform: translateY(-2px);
      box-shadow: 0 8px 20px rgba(0,0,0,0.12);
    }
    .writing-items:hover {
      transform: translateY(-2px);
      box-shadow: 0 8px 20px rgba(0,0,0,0.12);
    }
    .bs-items{
        align-items: center;
        border: 1px solid #e4e4e4;
        border-radius: 8px;
        cursor: pointer;
        display: flex;
        justify-content: center;
        box-shadow: 0 4px 10px rgba(0,0,0,0.08);
        flex-direction: column;
        gap: 4px;
        height: 80px;
        padding: 8px;
        width: 320px;
        position: relative;
        .img-icon{
          top: 10px;
          align-items: center;
          background-color: #fff;
          border: 1px solid #dfdfde;
          border-radius: 4px;
          display: flex;
          height: 22px;
          justify-content: center;
          position: absolute;
          right: 7px;
          width: 22px;
          z-index: 9;
        }
    }
    .writing-items{
        align-items: center;
        border: 1px solid #e4e4e4;
        border-radius: 8px;
        cursor: pointer;
        display: flex;
        flex-direction: column;
        gap: 4px;
        height: 148px;
        padding: 8px;
        width: 114px;
        position: relative;
         z-index: 1;
        .img-tp{
          background-color: #fff;
          background-repeat: no-repeat;
          background-size: 100% 100%;
          border: 1px solid #e4e4e4;
          height: 106px;
          position: relative;
          width: 100%;
        }
        .img-icon{
          bottom: 30px;
          align-items: center;
          background-color: #fff;
          border: 1px solid #dfdfde;
          border-radius: 4px;
          display: flex;
          height: 22px;
          justify-content: center;
          position: absolute;
          right: 7px;
          width: 22px;
          z-index: 9;
        }
    }
     .weiting-ischeck{
      background-color: #eef5ff;
      color:#0052d9 ;
      border: 2px solid #0052d9;
    }
    
  }
  .fm-style{
    display: flex;
    flex-wrap: wrap;
    gap: 50px;
    padding: 20px 0px;
    color: #666;
    font-size: 14px;

    .writing-items{
        width: 154px;
        //height: 220px;
        position: relative;
        padding: 1px;
        text-align: center;
       
        // border: 1px solid #e4e4e4;
        // border-radius: 12px;
        overflow: hidden;
        cursor: pointer;
        .img-tp{
          background-color: #fff;
          background-repeat: no-repeat;
          background-size: 100% 100%;
          // border: 1px solid #e4e4e4;
          height: 200px;
          position: relative;
          width: 154px;
          padding: 5px;
           margin-bottom: 12px;
        }
    }
     .weiting-ischeck{
      background-color: #eef5ff!important;
      border: 2px solid #0052d9!important;
      // width: 166px!important;
      // padding: 5px;
    }
    
  }
  .pb-btn{
      display: flex;
      flex-wrap: wrap;
      gap: 24px;
      margin-top: 36px;
      margin-bottom: 20px;
    }

  /* 写作资源 2×2 卡片网格 */
  .resource-grid{
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 16px;
    margin-top: 36px;
  }
  .resource-card{
    background: #fff;
    border: 1px solid #ebeef5;
    border-radius: 12px;
    padding: 14px 16px 10px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    transition: box-shadow 0.2s ease;
    min-width: 0;
  }
  .resource-card h1{
    margin: 0 0 4px;
  }
  .resource-card:hover{
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
  }
  /* 卡片内的选择按钮：随卡片宽度自适应，窄屏收窄、宽屏封顶，不留死板固定值 */
  .resource-card :deep(.uploadItem){
    width: clamp(240px, 70%, 380px);
    box-sizing: border-box;
  }
  .resource-card :deep(div.flex){
    flex-wrap: wrap;
  }
  .resource-card :deep(.file-lists){
    width: calc(33.333% - 48px);
    min-width: 180px;
    height: 36px;
    padding: 6px 12px;
    box-sizing: border-box;
  }
  /* 文件名不再写死 140px，占满 chip 剩余宽度，宽屏下不多留白 */
  .resource-card :deep(.file-lists .item){
    flex: 1;
    min-width: 0;
  }
  .resource-card :deep(.single-line-ellipsis){
    width: auto;
    max-width: 100%;
  }
}
/* 窄屏时网格退化为单列 */
@media (max-width: 900px) {
  .stpe1 .resource-grid{
    grid-template-columns: 1fr;
  }
}


:deep(.el-slider__button){
 width: 15px;
 height: 15px;
}
:deep(.el-slider__button :first){
  width: 6px;
  height: 6px;
}
.file-lists{
    align-items: center;
    background: #fff;
    border: 1px solid #ebebeb;
    border-radius: 8px;
    cursor: pointer;
    display: flex;
    height: 80px;
    justify-content: space-between;
    overflow: hidden;
    padding: 14px 12px;
    position: relative;
    width: 266px;
    .item{
        align-items: center;
        gap: 20px;
    }
    .file-img{
        width: 30px;
        height: 30px;
    }
}
</style>
