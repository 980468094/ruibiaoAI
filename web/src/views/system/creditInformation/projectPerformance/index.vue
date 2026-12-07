<template>

	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding">
        <template #actionbar-right>
            <fs-button type="primary" @click="showDialog" v-if="auth('performances:Create')">新增</fs-button>
          </template>
			<!-- <template #cell_url="scope">
				<el-tag size="small">{{ scope.row.url }}</el-tag>
			</template> -->
     <template #cell-rowHandle-left="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,true)" style="font-size: 14px;padding: 0px;">详情</el-button
        >
      </template>
      <template #cell-rowHandle-middle="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,false)" style="font-size: 14px;padding: 0px;" v-if="auth('performances:Update')">编辑</el-button
        >
      </template>
      <template #cell-rowHandle-right="scope">
        <el-button class="row-handle-btn" type="danger" link size="small" :title="scope.row.id"
          @click="delObj(scope.row.id)" style="font-size: 14px;padding: 0px;" v-auth="'performances:Delete'">删除</el-button
        >
      </template>
		</fs-crud>

		<!-- <permission ref="rolePermission"></permission> -->

	</fs-page>


  <el-dialog class="credit-edit-dialog" v-model="dialogFormVisible" :title="title" width="940">

	<p class="credit-subtitle">用于商务标「企业业绩」章节的业绩证明</p>

	<el-form ref="ruleFormRef" label-position="top" :model="ruleForm" :rules="rules" class="credit-edit-form">
	  <div class="credit-split" :class="{ 'is-empty': ruleForm.contract_scan1.length === 0 && !ruleForm.id }">
	    <!-- 左栏：业绩证明原件 -->
	    <aside class="credit-evidence">
	      <div class="credit-section-title">凭证</div>
	      <el-form-item prop="contract_scan1" class="credit-upload">
        <el-upload
          :auto-upload="false"
          v-model:file-list="ruleForm.contract_scan1"
          ref="uploadRef"
          :disabled="disabled"
          accept=".png, .jpg, .bmp, .pdf"
          class="upload-demo"
          :headers="upload.headers"
          :action="upload.url"
          drag
          list-type="picture"
          :limit="1"
          :on-success="handleFileSuccess"
          :on-change="handleFileChange"
          :before-upload="handleBeforeUpload"
          :on-preview="previewFile"
          :on-remove="(file, fileList) => handleRemoveFile(file, fileList)"
        >
          <template #file="{ file }">
            <div class="credit-file" @click.stop="previewFile(file)">
              <div class="credit-file__media">
                <img v-if="file.url && isImage(file)" :src="file.url" alt="业绩证明" class="credit-file__img">
                <div v-else class="credit-file__fallback">{{ file.name }}</div>
              </div>
              <div class="credit-file__name"><span>{{ file.name }}</span></div>
              <div class="credit-file__tools" v-if="title !== '业绩详情'">
                <button type="button" class="credit-file__tool" title="预览" aria-label="预览业绩证明"
                  @click.stop="previewFile(file)">
                  <el-icon><ZoomIn /></el-icon>
                </button>
                <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除业绩证明"
                  @click.stop="handleRemoveFile(file)">
                  <el-icon><Delete /></el-icon>
                </button>
              </div>
            </div>
          </template>

          <div v-if="ruleForm.contract_scan1.length === 0" class="credit-drop">
            <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
            <div class="credit-drop__title">上传业绩证明</div>
            <div class="credit-drop__hint">支持 png / jpg / bmp / pdf，单个文件不超过 100MB</div>
          </div>
        </el-upload>
      </el-form-item>
    </aside>

    <!-- 右栏：著录字段 -->
    <section class="credit-record">
      <div class="credit-section-title">著录信息</div>

      <div class="credit-grid">
        <el-form-item label="合同名称" prop="contract_name">
          <el-input :disabled="disabled" v-model="ruleForm.contract_name" placeholder="请输入合同名称" />
        </el-form-item>
        <el-form-item label="甲方名称" prop="party_a_name">
          <el-input :disabled="disabled" v-model="ruleForm.party_a_name" placeholder="请输入甲方名称" />
        </el-form-item>
        <el-form-item label="合同金额（万元）" prop="contract_amount_10k" class="field-num">
          <el-input
            :disabled="disabled"
            v-model="ruleForm.contract_amount_10k"
            placeholder="请输入合同金额"
            type="number"
            :precision="2"
          />
        </el-form-item>
        <el-form-item label="项目所在地" prop="project_location">
          <el-input :disabled="disabled" v-model="ruleForm.project_location" placeholder="请输入项目所在地" />
        </el-form-item>
        <el-form-item label="签约时间" prop="sign_date">
          <el-date-picker
            v-model="ruleForm.sign_date"
            type="date"
            :disabled="disabled"
            format="YYYY-MM-DD"
            value-format="YYYY-MM-DD"
            placeholder="请选择签约时间"
          />
        </el-form-item>
        <el-form-item label="项目状态" prop="project_status">
          <el-select :disabled="disabled" v-model="ruleForm.project_status" placeholder="请选择项目状态">
            <el-option label="未开始" value="1"></el-option>
            <el-option label="进行中" value="2"></el-option>
            <el-option label="已完成" value="3"></el-option>
            <el-option label="暂停" value="4"></el-option>
            <el-option label="终止" value="5"></el-option>
          </el-select>
        </el-form-item>
        <el-form-item label="项目类别" prop="project_category">
          <el-input :disabled="disabled" v-model="ruleForm.project_category" placeholder="请输入项目类别" />
        </el-form-item>
        <el-form-item label="项目概况" prop="project_overview">
          <el-input :disabled="disabled" v-model="ruleForm.project_overview" placeholder="请输入项目概况" />
        </el-form-item>
        <el-form-item label="核心设备" prop="core_equipment" class="is-wide">
          <el-input :disabled="disabled" v-model="ruleForm.core_equipment" placeholder="请输入核心设备" />
        </el-form-item>
      </div>
    </section>
  </div>

	</el-form>

	<template #footer>
	  <div class="credit-actions">
	    <el-button @click="handleCancel">取消</el-button>
	    <el-button v-if="!disabled" type="primary" @click="submitForm(ruleFormRef)">保存</el-button>
	  </div>
	</template>
  </el-dialog>

  <!-- 预览弹窗 -->
  <FilePreview
    v-model="previewDialogVisible"
    :file-data="currentPreviewFile"
    :title="previewTitle"
    @close="handlePreviewClose"
  />

</template>

<script lang="ts" setup>
import {ref, onMounted, reactive, watch} from 'vue';
import { auth } from '/@/utils/authFunction';
import { Session } from '/@/utils/storage';
import { Rename,AddObj,DelObj } from './api';
import { DelFile } from '../baseInfo/api';
import { ElMessage,ElMessageBox } from 'element-plus'
import { UploadUserFile, UploadInstance } from 'element-plus'
import { UploadFilled, ZoomIn, Delete } from '@element-plus/icons-vue'
import { useExpose, useCrud } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import _ from "lodash-es";
import  { FormInstance, FormRules } from 'element-plus'
import "element-plus/dist/index.css";
import "dayjs/locale/zh-cn";
import "@fast-crud/fast-crud/dist/style.css";
import { useRouter, useRoute } from 'vue-router'
import { getBaseURL } from '/@/utils/baseUrl'
const baseURL = import.meta.env.VITE_API_URL;
import FilePreview from '/@/components/FilePreview/index.vue';
const router = useRouter()
const route = useRoute()
// 预览相关状态
const previewDialogVisible = ref(false);
const currentPreviewFile = ref<any>(null);
const previewTitle = ref('文件预览');

// 判断是否为图片文件
const isImage = (file: UploadUserFile & { mime_type?: string }) => {
  // 检查文件对象是否存在
  if (!file) return false;
  
  // 如果存在mime_type属性，直接判断是否为图片
  if (file.mime_type) {
    return file.mime_type.startsWith('image/');
  }
  
  // 如果存在file.raw，检查其type是否为图片
  if (file.raw && file.raw instanceof File && file.raw.type.startsWith('image/')) {
    return true;
  }
  
  // 如果没有raw或type不是图片，则从url或name中检查文件扩展名
  const fileName = file.url || file.name || '';
  const imageExtensions = /\.(png|jpg|jpeg|bmp|gif|svg)(\?.*)?$/i;
  return imageExtensions.test(fileName);
};
const delObj = async (id: string) => {
  if (id) {
    ElMessageBox.confirm(
      '确定要删除这条记录吗？',
      '删除确认',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    ).then(async () => {
      try {
        await DelObj(id)
        ElMessage({
          type: 'success',
          message: '删除成功'
        })
        crudExpose.doRefresh();
      } catch (error: any) {
        ElMessage({
          type: 'error',
          message: error.message || '删除失败'
        })
      }
    })
  }
}
  
 const upload = {
        headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
        url: getBaseURL() + 'api/system/file/'
  }

// 文件上传前的格式校验
const handleBeforeUpload = (file: File) => {
  // 允许的文件类型
  const allowedTypes = ['image/png', 'image/jpeg', 'image/bmp', 'application/pdf'];
  const allowedExtensions = ['png', 'jpg', 'jpeg', 'bmp', 'pdf'];
  
  // 检查MIME类型
  const fileType = file.type;
  if (!allowedTypes.includes(fileType)) {
    // 检查文件扩展名作为备选方案
    const fileExtension = file.name.split('.').pop()?.toLowerCase();
    if (!fileExtension || !allowedExtensions.includes(fileExtension)) {
      ElMessage({ 
        type: 'error', 
        message: '请上传png、jpg、bmp格式的图片或pdf格式的文件!' 
      });
      return false;
    }
  }
  
  // 检查文件大小（100MB）
  const isLt100M = file.size / 1024 / 1024 < 100;
  if (!isLt100M) {
    ElMessage({ 
      type: 'error', 
      message: '上传文件大小不能超过100MB!' 
    });
    return false;
  }
  
  return true;
}

// 使用on-change事件处理文件大小限制
const handleFileChange = (file: UploadUserFile, fileList: UploadUserFile[]) => {
  // 只处理添加的文件
  if (file.status === 'ready') {
    const isLt10M = file.size! / 1024 / 1024 < 100;
    if (!isLt10M) {
      ElMessage({ 
        type: 'error', 
        message: '上传文件大小不能超过100MB!' 
      });
      // 从文件列表中移除超过大小限制的文件
      ruleForm.value.contract_scan1 = fileList.filter(item => item.uid !== file.uid);
    }
    
    // 同时进行格式校验
    const isValid = handleBeforeUpload(file.raw as File);
    if (!isValid) {
      // 如果格式校验失败，从文件列表中移除该文件
      ruleForm.value.contract_scan1 = fileList.filter(item => item.uid !== file.uid);
    }
  }
}

// 预览文件
const previewFile = async (file: UploadUserFile) => {
  try {
    if (file.raw instanceof File) {
      // 未上传的文件，使用File对象
      currentPreviewFile.value = file.raw;
    } else if (file.url) {
      // 已上传成功的文件，使用返回的URL
      currentPreviewFile.value = {
        url: file.url,
        name: file.name || '业绩证明',
        id: file_id.value
      };
    } else {
      ElMessage.warning('无法预览此文件');
      return;
    }
    
    previewTitle.value = file.name || '业绩证明预览';
    previewDialogVisible.value = true;
  } catch (error) {
    console.error('预览文件失败:', error);
    ElMessage.error('预览文件失败');
  }
};

// 处理预览弹窗关闭
const handlePreviewClose = () => {
  currentPreviewFile.value = null;
  previewTitle.value = '文件预览';
};

// 取消按钮处理函数，关闭弹窗并重置表单
const handleCancel = () => {
  // 关闭弹窗
  dialogFormVisible.value = false;
  
  // 延迟重置表单，确保弹框完全关闭后再重置
  setTimeout(() => {
    resetFormData();
  }, 0);
};

// 重置表单数据的函数
const resetFormData = () => {
  // 重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 重置响应式数据
  ruleForm.value = {
    name: '',
    contract_name: '',
    party_a_name: '',
    contract_amount_10k: '',
    project_location: '',
    project_overview: '',
    core_equipment: '',
    contract_scan1: [],
    certificateDate: [],
    file_list: null
  };
  
  // 重置文件相关状态
  file_id.value = null;
  isUploading.value = false;
  contract_scan1.value = [];
};

// 处理文件删除
const handleRemoveFile = (file: UploadUserFile, fileList?: UploadUserFile[]) => {
  try {
    // 如果提供了fileList，则直接使用
    if (fileList) {
      ruleForm.value.contract_scan1 = fileList;
    } else {
      // 如果没有提供fileList，从当前文件列表中移除指定文件
      ruleForm.value.contract_scan1 = ruleForm.value.contract_scan1.filter(item => item.uid !== file.uid);
    }
    // 如果文件列表为空，清空contract_scan字段
    if (ruleForm.value.contract_scan1.length === 0) {
      contract_scan1.value = '';
    }
    ElMessage.success('文件已删除');
  } catch (error) {
    console.error('删除文件失败:', error);
    ElMessage.error('删除文件失败');
  }
};



let drawerVisible = ref(false);
let roleId = ref(null);
let roleName = ref(null);

const size = ref<'default' | 'large' | 'small'>('default')

const rolePermission = ref();
// crud组件的ref
const crudRef = ref();
// crud 配置的ref
const crudBinding = ref();
const contract_scan1 = ref<UploadUserFile[]>([])
const dialogFormVisible = ref(false);
const contract_scan = ref('')
interface RuleForm {
  id?: string
  name: string
  contract_name: string
  party_a_name: string
  contract_amount_10k: string
  project_location: string
  project_overview: string
  core_equipment: string
  certificateDate?: string[]
  purpose: string
  valid_from: string
  valid_to: string
  q_type: string
  status: string
  contract_scan1: UploadUserFile[],
}
const ruleFormRef = ref<FormInstance>()
let ruleForm = ref<RuleForm>({
	name: '',
  contract_name: '',
  party_a_name: '',
  contract_amount_10k: '',
  project_location: '',
  project_overview: '',
  core_equipment: '',
  purpose: '',
  contract_scan1: [],
  certificateDate: [],
  file_list: null
})
const file_id = ref(null)
const isUploading = ref(false)
const handleFileSuccess= async function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    try {
      // 上传成功后，将返回的id作为file_id
      const uploadedFileId = response.data.id;
      file_id.value = uploadedFileId;
      // 文件上传完成，执行保存逻辑
      if (isUploading.value) {
        await saveFormData()
        isUploading.value = false
      }
      
      if (!uploadedFileId) {
        throw new Error('文件上传成功但未返回id');
      }
     } catch (error: any) {
      
      ElMessage({
        type: 'error',
        message: error.message || '保存项目业绩失败'
      });
    }
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
    fileList[0].status = 'ready'
  }
}
const disabled = ref(false)
const title = ref('新增业绩')
const showDialog = () =>{
  // 先重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 打开弹框
	dialogFormVisible.value = true;
  disabled.value = false
  title.value = '新增业绩'
  
  // 重置表单数据
  ruleForm.value = {
	  name: '',
    contract_name: '',
    party_a_name: '',
    contract_amount_10k: '',
    project_location: '',
    project_overview: '',
    core_equipment: '',
    contract_scan1: [],
    certificateDate: [],
    file_list: null
  };
  
  // 重置文件相关状态
  file_id.value = null;
  isUploading.value = false;
  contract_scan1.value = [];
	
}

const handleDetail = async (row: any, flag: boolean) => {
  // 先重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 创建row对象的深拷贝，避免直接修改原始数据
  ruleForm.value = { ...row };
  
  // 安全地处理证书文件显示
  if (ruleForm.value.file_list) {
    ruleForm.value.contract_scan1 = [{
      name: '业绩证明',
      url: ruleForm.value.file_list.url ? ruleForm.value.file_list.url : ruleForm.value.file_list.file_url,
      id: ruleForm.value.file_list.id,
      status: 'success',
      mime_type: ruleForm.value.file_list.mime_type
    }];
    ruleForm.value.contract_amount_10k = ruleForm.value.contract_amount_10k ? Number(ruleForm.value.contract_amount_10k) : 0
    file_id.value = ruleForm.value.file_list.id
    contract_scan1.value = ruleForm.value.file_list;
  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.contract_scan1 = [];
    contract_scan1.value = '';
  }
  
  // 设置对话框标题和禁用状态
  title.value = flag ? '业绩详情' : '业绩编辑';
  disabled.value = flag;
  
  // 显示对话框
  dialogFormVisible.value = true;
}
const uploadRef = ref<UploadInstance>()
 
const submitForm = async (formEl: FormInstance | undefined) => {
  if (!formEl) return
  
  try {
    // 使用Promise版本的validate
    const valid = await formEl.validate()
    
    if (valid) {
      // 如果有新文件需要上传，先上传文件
      if(ruleForm.value.contract_scan1.length>0 && ruleForm.value.contract_scan1[0].status=='ready'){
        isUploading.value = true
        uploadRef.value!.submit()
        // 等待文件上传完成后再执行保存逻辑
        return
      }
      // 如果没有新文件需要上传，直接保存数据
      await saveFormData()
    }
  } catch (error) {
  }
}

// 保存表单数据的函数
const saveFormData = async () => {
  // 统一使用Rename方法提交表单数据
  const saveData = {
      ...ruleForm.value,
      library:route.query.id,
      file_list: file_id.value
    };
  
  let res: any = {}
  if(ruleForm.value.id){
    res = await Rename(saveData, ruleForm.value.id)
    // 如果更新了文件，删除旧文件
    if(file_id.value !== ruleForm.value.file_list?.id && ruleForm.value.file_list?.id) {
      // 这里可以调用删除文件的接口
      await DelFile(ruleForm.value.file_list.id)
    }
  } else {
    res = await AddObj(saveData, null) // 新增时传入null作为id
  }
  
  if (res && res.code === 2000) {
    ElMessage({ type: 'success', message: ruleForm.value.id ? '更新成功' : '新增成功' })
    dialogFormVisible.value = false
    // 保存成功后重置表单
    resetFormData()
    crudExpose.doRefresh()
  } else {
    ElMessage({ type: 'error', message: (res && res.msg) || '操作失败' })
  }
}

const handleDrawerOpen = (row: any) => {
	roleId.value = row.id;
	roleName.value = row.name;
	drawerVisible.value = true;
};

const rules = reactive<FormRules<RuleForm>>({
 
  contract_name: [
    { required: true, message: '请输入合同名称', trigger: 'blur' },
    // { min: 1, max: 50, message: '', trigger: 'blur' },
  ],
  party_a_name: [
    { required: false, message: '请输入甲方名称', trigger: 'blur' },
    // { min: 1, max: 50, message: '', trigger: 'blur' },
  ],
  project_overview: [
    { required: false, message: '请输入项目概况', trigger: 'blur' },
    // { min: 1, max: 100, message: '', trigger: 'blur' },
  ],
  core_equipment: [
    { required: false, message: '请输入核心设备', trigger: 'blur' },
    // { min: 1, max: 100, message: '', trigger: 'blur' },
  ],
  contract_amount_10k: [
    { required: true, message: '请输入合同金额', trigger: 'blur' },
  ],
  certificateDate: [
    { required: true, message: '请选择资质有效期', trigger: 'blur' },
  ],
  contract_scan1:[
     { required: true, message: '请上传企业资质证书', trigger: 'blur' },

  ]
})


const { crudExpose } = useExpose({ crudRef, crudBinding });
// 你的crud配置
const { crudOptions } = createCrudOptions({ crudExpose, rolePermission, handleDrawerOpen });

// 初始化crud配置
const { resetCrudOptions } = useCrud({
  crudExpose,
  crudOptions,
  context: {},
});

// 页面打开后获取列表数据
onMounted( async () => {

  // const newOptions = await handleColumnPermission(GetPermission,crudOptions)


  //重置crudBinding
  //resetCrudOptions(newOptions);
  crudExpose.doRefresh();
});

// 切换资信库（路由 id 变化）时刷新列表，避免显示上一个企业的数据
watch(() => route.query.id, () => {
  crudExpose.doRefresh();
});

defineExpose(rolePermission);
</script>
