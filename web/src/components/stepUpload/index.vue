<template>
	<div>
        <div style="margin: 10px 0 12px;gap: 20px;" class="flex">
            <div class="uploadItem"   @click="chooseFile(props.type,false)">
              <el-icon size="26"><Memo /></el-icon>
              <div style="padding-left: 5px;">从{{props.title}}选择</div>
            </div>
        </div>
        <div class="flex" style="gap: 10px;">
             <div class="file-lists" v-for="(file,idx) in fileLists" :key="idx">
                    <div class="flex item">
                        <!-- <img class="file-img" v-if="file.name.includes('.doc')" :src="doc" /> -->
                        <img :src="fileIcon" style="width: 20px;height: 20px;"/>
                        <div> 
                            <div class="single-line-ellipsis" style="font-size: 14px;font-weight: 500;color: #000;">{{ file.name }} </div>
                            <!-- <div>{{ file.size }}</div> -->
                        </div>
                    </div>
                    <div class="stutas">
                        <div v-if="jxStatu" style="color:#716FF5"><el-icon class="is-loading"><Loading /></el-icon>解析中</div>
                        <div style="color: red" @click="delNode(file,idx)"><el-icon><Delete /></el-icon></div>
                    </div>
                </div>
        </div>
		
    </div>
	<el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;" :title="title" v-model="dialogVisiable" width="30%" top="0" @close="closeDialog">
		<div v-if="props.type!=='company_name'">
			<div style="flex-direction: column;align-items: flex-start;" v-if="fileD.length>0">
				<div v-for="(file,idx) in fileD" :key="idx" style="width: 100%;padding: 10px 0;border-bottom: 1px solid #eee;">
		 			<div class="flex" style="align-items: center;gap:10px;cursor: pointer;" :class="`${file.isCheck ? 'ischeck' : ''}`">
						<el-checkbox v-model="file.isCheck" size="large" @click="flieChoose(file,idx,false)"/>
						<img :src="fileIcon" style="width: 20px;height: 20px;" @click="flieChoose(file,idx,true)"/>
						<div @click="flieChoose(file,idx,true)">{{ file.name }}</div>
						<!-- <img :src="fileIcon" style="width: 20px;height: 20px;" @click="flieChoose(file,idx,false)"/>
						<div @click="flieChoose(file,idx,false)">{{ file.name }}</div> -->
					</div>
				</div>
			</div>
			<div v-else>暂无数据</div>
		</div>
		<div v-else>
			<div style="flex-direction: column;align-items: flex-start;" v-if="fileD.length>0">
				<el-radio-group v-model="radio1">

				<div v-for="(file,idx) in fileD" :key="idx" style="width: 100%;padding: 10px 0;border-bottom: 1px solid #eee;">
					<el-radio :label="file.id" :value="file.id">
		 			<div class="flex" style="align-items: center;gap:10px;cursor: pointer;">
						<!-- <el-checkbox v-model="file.isCheck" size="large" @click="flieChoose(file,idx,false)"/> -->
						<img :src="fileIcon" style="width: 20px;height: 20px;" />
						<div>{{ file.name }}</div>
						<!-- <img :src="fileIcon" style="width: 20px;height: 20px;" @click="flieChoose(file,idx,false)"/>
						<div @click="flieChoose(file,idx,false)">{{ file.name }}</div> -->
					</div>
					</el-radio>
				</div>
				</el-radio-group>
			</div>
			<div v-else>暂无数据</div>
		</div>  
		<template #footer>
		<span class="dialog-footer">
			<el-button @click="dialogVisiable = false">取消</el-button>
			<el-button v-if="!isUpload" :disabled="chooseData=={}" type="primary" @click="addfile">
			确定
			</el-button>
			<el-upload
				v-else
				style="display: inline-block;padding-left: 10px;"
				class="upload-demo"
				:accept="accept"
				v-model:file-list="file"
				:name="fileTyle"
				:data="{gallery: fileTyle=='image' ? gallery : undefined}"
				:headers="upload.headers"
				:action="getBaseURL() + url"
				:disabled="isUploading"
				multiple
				auto-upload
				:limit="10"
				:on-progress="handleFileUploadProgress"
				:on-success="handleFileSuccess"
			>
				<el-button :disabled="chooseData=={}" type="primary">确定</el-button>
				<template #file="{ file }">
					<div></div>
				</template>
			</el-upload>
		</span>
		</template>
	</el-dialog>
	<el-dialog class="my-custom-dialog" :append-to-body="false"  style="border-radius: 10px;" :title="title +' / ' + fatherChoose.name" v-model="ischildFile" width="50%" top="0" @close="closeDialog">
		<div v-if="props.type!=='picture_id'">
			<!-- <el-checkbox-group
				v-model="checkedChildren"
			>
				<el-checkbox v-for="(item,idx) in childrenList" :key="idx" :label="item.id">{{
				item.name
				}}</el-checkbox>
			</el-checkbox-group> -->
			<el-table
				ref="multipleTableRef"
				:data="childrenList"
				style="width: 100%"
				:show-header="false"
				@selection-change="handleSelectionChange"
			>
				<el-table-column type="selection" width="55" />
					<el-table-column type="index" width="50" />
					<el-table-column label="文件">
					<template #default="scope">{{ scope.row.file }}</template>
					</el-table-column>
					</el-table>
		</div>
		<div v-else>
			<template v-if="childrenList.length">
				<div class="flex" style="gap: 10px;flex-wrap: wrap;">
					<div class="flex itemsImg" v-for="(ite,idx) in childrenList" :key="idx" @click="ite.isCheck = !ite.isCheck">
						<el-checkbox v-model="ite.isCheck"  @click.stop></el-checkbox>
						<img class="file-img" :src="ite.image"  style="width: 80px;height: 80px;"/>
					</div>
				</div>
			</template>
			<template v-else>
				<el-empty description="暂无数据" />
			</template>
		</div>
		<template #footer>
		<span class="dialog-footer">
			<el-button @click="ischildFile = false">取消</el-button>
			<el-button :disabled="chooseData=={}" type="primary" @click="addfile">
			确定
			</el-button>
		</span>
		</template>
	</el-dialog>
</template>

<script setup  lang="ts">
import {  computed,ref, onMounted } from 'vue';
import ppt from '/@/assets/img/documentSet/PPT.png'
import doc from '/@/assets/img/documentSet/DOC.png'
import fileIcon from '/@/assets/img/documentSet/ic_folder.svg'
import * as fileApi from '/@/views/system/documentSet/api';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { ElMessage } from 'element-plus';
const emit = defineEmits(['getData']);

const props = defineProps({
	fileList: {
		type: Object,
	},
    type:{
        type: String,
    },
	title: {
		type: String,
	}
})
const chooseData:any = ref({})
let url = ref('')
const upload = {
  headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
  url: getBaseURL() + 'api/system/file/'
}
const radio1 = ref("")
const isUpload = ref(false);
const dialogVisiable = ref(false);


const ischildFile = ref(false)
const fatherChoose = ref({})
const checkedChildren = ref([])
const childrenList = ref([])


const accept = computed(()=>{
  if(props.type=='picture_id'){
    return '.png, .jpg, .jpeg, .svg'
  } else{
    return '.doc, .docx, .pdf, .xlsx, .xls'
  } 
})
function closeDialog() {
	dialogVisiable.value = false;
}
const fileD = ref([])
const handleSelectionChange = (val: any) => {
  checkedChildren.value = val
}
const delNode = (feil:any,index:number)=>{
  // 从fileLists数组中删除指定索引的元素
  fileLists.value.splice(index, 1);
  fileD.value.forEach((item: any, key: number) => {
			if(item.id == feil.id){
				item.isCheck = false
			}
		})
  // 发送事件通知父组件更新数据
  if (fileLists.value.length > 0) {
    const ids = fileLists.value.map(item => item.id);
    emit('getData', { choose: ids, type: props.type });
  } else {
    // 如果没有文件了，发送空数组
    emit('getData', { choose: [], type: props.type });
  }
}
// 初始化时自动获取文件列表
onMounted(() => {
  initFileList();
});

// 初始化获取文件列表的函数
const initFileList = function() {
  // 匿名浏览不拉取需鉴权的下拉选项（匿名请求返回 code:4000 会产生未处理的 Promise 拒绝）；
  // 登录后重新进入本页组件重新挂载时再加载
  if (!Session.get('token')) return;
  if(props.type=="knowledges_name_company"){
  	fileApi.GetListQyzsk().then((res: any) => {
      if(res.code==2000){
    	res.data.forEach(item=>{
    		item.isCheck = false
    	})
        fileD.value = res.data
        // 数据加载完成后，对比fileList和fileD
        matchAndUpdateFileList();
      }
    });
  } else if(props.type=="knowledges_name_person"){
  	fileApi.GetListGrzsk().then((res: any) => {
      if(res.code==2000){
    	res.data.forEach(item=>{
    		item.isCheck = false
    	})
        fileD.value = res.data
        // 数据加载完成后，对比fileList和fileD
        matchAndUpdateFileList();
      }
    });
  } else if(props.type=='picture_id'){
  	fileApi.GetListTk().then((res: any) => {
      if(res.code==2000){
    	res.data.forEach(item=>{
    		item.isCheck = false
    	})
        fileD.value = res.data
        // 数据加载完成后，对比fileList和fileD
        matchAndUpdateFileList();
      }
    });
  } else {
  	fileApi.GetListZxk().then((res: any) => {
      if(res.code==2000){
    	res.data.forEach(item=>{
    		item.isCheck = false
    	})
        fileD.value = res.data
        // 数据加载完成后，对比fileList和fileD
        matchAndUpdateFileList();
      }
    });
  }
}

// 对比fileList和fileD数组的id，如果相同则设置isCheck为true并添加到fileLists
const matchAndUpdateFileList = function() {
  // 确保fileD和props.fileList都有数据
  if(!fileD.value || !fileD.value.length || !props.fileList){
    return;
  }
  
  // 清空现有的fileLists（保留jxStatu属性）
  fileLists.value.splice(0, fileLists.value.length);
  
  try {
    // 将fileList转换为数组（防止传入的不是数组）
    const fileListArray = Array.isArray(props.fileList) ? props.fileList : [props.fileList];
    
    // 遍历fileD数组，查找匹配的id
    fileD.value.forEach(item => {
      // 检查fileList中是否有与当前item.id匹配的项
      const isMatch = fileListArray.some(fileListId => {
        // 处理不同类型的fileListId（可能是对象或直接的id值）
        if(typeof fileListId === 'object' && fileListId !== null){
          return fileListId.id === item.id;
        } else if(typeof fileListId === 'string' || typeof fileListId === 'number'){
          return fileListId === item.id;
        }
        return false;
      });
      
      // 如果匹配，设置isCheck为true并添加到fileLists
      if(isMatch){
        item.isCheck = true;
        fileLists.value.push({...item});
      } else {
        item.isCheck = false;
      }
    });
    
    // 如果有匹配的数据，触发一次getData事件
    if(fileLists.value.length > 0){
      const ids = fileLists.value.map(item => item.id);
      emit('getData', { choose: ids, type: props.type });
    }
  } catch (error) {
    console.error('对比fileList和fileD时发生错误:', error);
  }
}

// 显示弹框，不再重新获取列表数据
const chooseFile = function(type:string,flag:boolean){
  isUploading.value = false
  dialogVisiable.value = true
  isUpload.value = flag
}

const isUploading = ref(false)
const handleFileUploadProgress=function (event:any, file:any, fileList:any) {
  isUploading.value = true
  fileLists.value.jxStatu = true
}
const jxStatu = ref(false)
const fileLists = ref([])
const file = ref<UploadUserFile[]>([])
// 文件上传成功处理 
const handleFileSuccess=function (response:any, file:any, fileList:any) {
  // isUploading.value = false
  
   if(response.code == 2000){
	dialogVisiable.value = false
	fileLists.value = fileList
	fileLists.value.jxStatu = false
	file.value = fileList
    ElMessage({
      type: 'success',
      message: '上传成功'
    })
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
  }
  // num.value++
  // getData()

}
const addfile = function(){
	if(!ischildFile.value){

		
		fileLists.value = []
			// fileLists.value.push({
			// 	size: chooseData.value.file_size,
			// 	name: chooseData.value.name,
			// 	...chooseData.value
			// })	
		let ids:any[] = []
		if(props.type!=='company_name'){
			fileD.value.forEach(item=>{
			if(item.isCheck==true){
				fileLists.value.push({
					...item
				})	
				ids.push(item.id)
			}
			})
			dialogVisiable.value = false
			jxStatu.value = false
			emit('getData', { choose: ids,type: props.type })
		} else {
			fileApi.checkIdentity(radio1.value).then((res: any) => {
				if(res.code==2000&&res.data.has_authorized_representative&&res.data.has_legal_representative){
					fileLists.value.push({
						...fileD.value.find(item=>item.id==radio1.value)
					})
					dialogVisiable.value = false
					jxStatu.value = false
					emit('getData', { choose: props.type!=='company_name'?ids:radio1.value,type: props.type })

				} else {
					ElMessage({
						type: 'error',
						message: res.msg
					})
					return
				}
			})
		}
		
		
		
		
		//chooseData传回父组件 
		
	} else{
		if(props.type==="picture_id"){
			let list =  []
			childrenList.value.forEach(item=>{
				if(item.isCheck){
					list.push(item)
					fileLists.value.push({
						size: item.file_size,
						name: item.name,
						...item
					})	
				}
			})
			emit('getData', { choose:list,type: props.type })

		} else {
			checkedChildren.value.forEach(item=>{
					fileLists.value.push({
						size: item.file_size,
						name: item.name,
						...item
					})
			})
			emit('getData', { choose:checkedChildren.value,type: props.type })
		}
		
		ischildFile.value = false
		//checkedChildren传回父组件
		
	}
}
const fileTyle = ref('')
const gallery = ref(0)
const flieChoose = function(res: any ,idx: number,flag:boolean){

	// if(props.type == 'company_name'){
	if(flag){
		fileD.value.forEach((item: any, index: number) => {
			if(idx == index){
				item.isCheck = !item.isCheck
			}
		})
	}

}

</script>

<style lang="scss" scoped>
.itemsImg{
	align-items: center;
	gap: 10px;
}
 .uploadItem{
	display: flex;
	// justify-content: center;
	width: 400px;
	height: 60px;
	align-items:center ;
	cursor: pointer;
	padding: 0 16px;;
	color: #333;
	font-size: 14px;
	font-weight: 500;
	border-radius: 10px;
	border: 1px solid #99999950;
	background: url('/@/assets/img/documentSet/knowledge_bg1.png') no-repeat center;
}
 .uploadItem:hover {
      transform: translateY(-2px);
      box-shadow: 0 8px 20px rgba(0,0,0,0.12);
    }
.flex{
	display: flex;
}
.ischeck{
     
      color:#0052d9!important;
      // width: 166px!important;
      // padding: 5px;
    }
.uploadcantian{
    padding: 0 10px;
    cursor: pointer;
    background: url('/@/assets/img/documentSet/knowledge_bg1.png') no-repeat center;
    border: 1px solid #99999950;
    border-radius: 10px;
    align-items: center;
    height: 85px;
}
.el-upload__text{
    width: 240px;
    height: 70px;
    text-align: left;
    p{
        color: #999;
        font-family: PingFangSC, PingFang SC;
        font-size: 12px;
        font-weight: 400;
        height: 16px;
        line-height: 20px;
        margin-top: 4px;
    }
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
.stutas{
    position: absolute;
    right: 10px;
    // top: 0px;
	display: flex;
	gap:10px;
	flex-direction: column;
    align-items: center;
    
}
.single-line-ellipsis {
  width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>

