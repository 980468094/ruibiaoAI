<template>

	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding">
			   <template #actionbar-right>
        			<fs-button type="primary" @click="showDialog" v-if="auth('finances:Create')">新增</fs-button>
      			</template>
			<!-- <template #cell_url="scope">
				<el-tag size="small">{{ scope.row.url }}</el-tag>
			</template> -->
     <template #cell-rowHandle-left="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,true)" style="font-size: 14px;padding: 0px;" v-auth="'finances:Retrieve'">详情</el-button
        >
      </template>
      <template #cell-rowHandle-middle="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,false)" style="font-size: 14px;padding: 0px;" v-auth="'finances:Update'">编辑</el-button
        >
      </template>
      <template #cell-rowHandle-right="scope">
        <el-button class="row-handle-btn" type="danger" link size="small" :title="scope.row.id"
          @click="delObj(scope.row.id)" style="font-size: 14px;padding: 0px;" v-auth="'finances:Delete'">删除</el-button
        >
      </template>
		</fs-crud>

		<!-- <permission ref="rolePermission"></permission> -->

	</fs-page>


  <el-dialog class="credit-edit-dialog" v-model="dialogFormVisible" :title="title" width="900">
    <p class="credit-subtitle">用于商务标「财务信息」章节的财务佐证</p>

    <el-form ref="ruleFormRef" label-position="top" :model="ruleForm" :rules="rules" class="credit-edit-form">
      <div class="credit-split" :class="{ 'is-empty': ruleForm.file1.length === 0 && !ruleForm.id }">
        <!-- 左栏：财务凭证原件 -->
        <aside class="credit-evidence">
          <div class="credit-section-title">凭证</div>
          <el-form-item prop="file1" class="credit-upload">
            <el-upload
              :auto-upload="false"
              v-model:file-list="ruleForm.file1"
              ref="uploadRef"
              :disabled="disabled"
              accept=".png, .jpg, .bmp, .pdf"
              :headers="upload.headers"
              :action="upload.url"
              class="upload-demo"
              drag
              list-type="picture"
              :limit="1"
              :before-upload="handleBeforeUpload"
              :on-success="handleFileSuccess"
              :on-change="handleFileChange"
              :on-preview="previewFile"
            >
              <template #file="{ file }">
                <div class="credit-file" @click.stop="previewFile(file)">
                  <div class="credit-file__media">
                    <img v-if="file.url && isImage(file)" :src="file.url" alt="财务文件" class="credit-file__img">
                    <div v-else class="credit-file__fallback">{{ file.name }}</div>
                  </div>
                  <div class="credit-file__name"><span>{{ file.name }}</span></div>
                  <div class="credit-file__tools" v-if="title !== '财务文件详情'">
                    <button type="button" class="credit-file__tool" title="预览" aria-label="预览财务文件"
                      @click.stop="previewFile(file)">
                      <el-icon><ZoomIn /></el-icon>
                    </button>
                    <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除财务文件"
                      @click.stop="handleRemoveFile(file)">
                      <el-icon><Delete /></el-icon>
                    </button>
                  </div>
                </div>
              </template>

              <div v-if="ruleForm.file1.length === 0" class="credit-drop">
                <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
                <div class="credit-drop__title">上传财务文件</div>
                <div class="credit-drop__hint">支持 png / jpg / bmp / pdf，单个文件不超过 100MB</div>
                <div class="credit-drop__note">需为清晰、完整的彩色原件扫描件或数码照</div>
              </div>
            </el-upload>
          </el-form-item>
        </aside>

        <!-- 右栏：著录信息 -->
        <section class="credit-record">
          <div class="credit-section-title">著录信息</div>
          <div class="credit-grid">
            <el-form-item label="文件名称" prop="file_name">
              <el-input :disabled="disabled" v-model="ruleForm.file_name" placeholder="请输入文件名称" />
            </el-form-item>
            <el-form-item label="文件编号" prop="certificate_no" class="field-code">
              <el-input :disabled="disabled" v-model="ruleForm.certificate_no" placeholder="请输入文件编号" />
            </el-form-item>
            <el-form-item label="文件类型" prop="file_type">
              <el-select :disabled="disabled" v-model="ruleForm.file_type" placeholder="请选择文件类型">
                <el-option label="审计报告" value="1"></el-option>
                <el-option label="资产负债表" value="2"></el-option>
                <el-option label="利润表" value="3"></el-option>
                <el-option label="现金流量表" value="4"></el-option>
                <el-option label="纳税" value="5"></el-option>
                <el-option label="其他" value="6"></el-option>
              </el-select>
            </el-form-item>
            <el-form-item label="资质有效期" prop="certificateDate">
              <el-date-picker
                v-model="ruleForm.certificateDate"
                type="daterange"
                :disabled="disabled"
                range-separator="-"
                start-placeholder="年-月-日"
                end-placeholder="年-月-日"
                format="YYYY-MM-DD"
                value-format="YYYY-MM-DD"
              />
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
import { ref, onMounted, reactive, watch} from 'vue';
import { Session } from '/@/utils/storage';
import { auth } from '/@/utils/authFunction';

import { Rename, AddObj, DelObj } from './api';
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
 const upload = {
        headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
        url: getBaseURL() + 'api/system/file/'
  }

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

// 文件上传前的格式校验
const handleBeforeUpload = (file: UploadUserFile) => {
  // 验证文件大小不超过100MB
  const isLt100M = file.size! / 1024 / 1024 < 100;
  if (!isLt100M) {
    ElMessage({ 
      type: 'error', 
      message: '上传文件大小不能超过100MB!' 
    });
    return false;
  }
  
  // 验证文件格式
  const fileName = file.name || '';
  const fileExtension = fileName.substring(fileName.lastIndexOf('.') + 1).toLowerCase();
  const allowedExtensions = ['png', 'jpg', 'jpeg', 'bmp', 'pdf'];
  
  // 检查文件扩展名
  if (!allowedExtensions.includes(fileExtension)) {
    ElMessage({ 
      type: 'error', 
      message: '文件格式错误，请上传png、jpg、bmp图片格式或PDF文件!' 
    });
    return false;
  }
  
  // 检查MIME类型（放宽检查，主要依赖扩展名校验）
  const fileType = file.type || '';
  const isImage = fileType.startsWith('image/');
  const isPdf = fileType === 'application/pdf' || fileExtension === 'pdf';
  
  // 如果有MIME类型，确保是图片或PDF
  if (fileType && !isImage && !isPdf) {
    ElMessage({ 
      type: 'error', 
      message: '文件格式错误，请上传png、jpg、bmp图片格式或PDF文件!' 
    });
    return false;
  }
  
  return true;
};

// 使用on-change事件处理文件选择和校验
const handleFileChange = (file: UploadUserFile, fileList: UploadUserFile[]) => {
  // 只处理添加的文件
  if (file.status === 'ready') {
    // 调用上传前的校验函数
    const isValid = handleBeforeUpload(file);
    if (!isValid) {
      // 从文件列表中移除无效文件
      ruleForm.value.file1 = fileList.filter(item => item.uid !== file.uid);
    }
  }
};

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
        name: file.name || '财务文件',
        id: file_id.value
      };
    } else {
      ElMessage.warning('无法预览此文件');
      return;
    }
    
    previewTitle.value = file.name || '财务文件预览';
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

// 处理文件删除
const handleRemoveFile = (file: UploadUserFile) => {
  try {
    // 从文件列表中移除指定文件
    ruleForm.value.file1 = ruleForm.value.file1.filter(item => item.uid !== file.uid);
    // 如果是已上传的文件，清除对应的证书文件路径
    if (file.url && file1.value) {
      file1.value = '';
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
const file1 = ref<any>('')
const file_id = ref(null)
const isUploading = ref(false)
const dialogFormVisible = ref(false);
const file = ref('')
interface RuleForm {
  id?: string
  name: string
  patent_no: string
  certificateDate?: string[]
  category: string
  valid_from: string
  valid_to: string
  type: string
  status: string
  file1: UploadUserFile[],
  file_list: null
}
const ruleFormRef = ref<FormInstance>()
let ruleForm = ref<RuleForm>({
	name: '',
  patent_no: '', 
  category: '',
  type: '',
  file1: [],
  certificateDate: [],
  status: '',
  valid_from: '',
  valid_to: '',
  file_list: null
})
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
        message: error.message || '保存财务文件失败'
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
const title = ref('新增财务文件')
const showDialog = () =>{
  // 先重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 打开弹框
	dialogFormVisible.value = true;
  disabled.value = false
  title.value = '新增财务文件'
  
  // 重置表单数据
  ruleForm.value = {
    name: '',
    patent_no: '', 
    category: '',
    type: '',
    file1: [],
    certificateDate: [],
    status: '',
    valid_from: '',
    valid_to: '',
    file_list: null
  };
  
  // 重置文件相关状态
  file_id.value = null;
  isUploading.value = false;
  file1.value = '';
	
}

const handleDetail = async (row: any, flag: boolean) => {
  // 先重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 创建row对象的深拷贝，避免直接修改原始数据
  const rowData = { ...row };
  ruleForm.value = rowData;
  
  // 安全地处理证书文件显示
  if (ruleForm.value.file_list) {
    ruleForm.value.file1 = [{
      name: '财务文件',
      url: ruleForm.value.file_list.url ? ruleForm.value.file_list.url : ruleForm.value.file_list.file_url,
      id: ruleForm.value.file_list.id,
      status: 'success',
      mime_type: ruleForm.value.file_list.mime_type
    }];
    file_id.value = ruleForm.value.file_list.id
    file1.value = ruleForm.value.file_list;
  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.file1 = [];
    file1.value = '';
  }
  
  // 设置对话框标题和禁用状态
  title.value = flag ? '财务文件详情' : '财务文件编辑';
  disabled.value = flag;
  
  // 安全地处理日期范围显示
  if (ruleForm.value.validity_start && ruleForm.value.validity_end) {
    ruleForm.value.certificateDate = [ruleForm.value.validity_start, ruleForm.value.validity_end];
  } else {
    ruleForm.value.certificateDate = [];
  }
  
  // 显示对话框
  dialogFormVisible.value = true;
}
const uploadRef = ref<UploadInstance>()
 
// 重置表单数据的函数
const resetFormData = () => {
  // 重置表单验证状态
  if (ruleFormRef.value) {
    ruleFormRef.value.resetFields();
  }
  
  // 重置响应式数据
  ruleForm.value = {
    name: '',
    patent_no: '', 
    category: '',
    type: '',
    file1: [],
    certificateDate: [],
    status: '',
    valid_from: '',
    valid_to: '',
    file_list: null
  };
  
  // 重置文件相关状态
  file_id.value = null;
  isUploading.value = false;
  file1.value = '';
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

const submitForm = async (formEl: FormInstance | undefined) => {
  if (!formEl) return
  
  try {
    // 使用Promise版本的validate
    const valid = await formEl.validate()
    
    if (valid) {
      // 处理日期范围
      if (ruleForm.value.certificateDate && Array.isArray(ruleForm.value.certificateDate) && 
      ruleForm.value.certificateDate.length >= 2 && 
      ruleForm.value.certificateDate[0] && ruleForm.value.certificateDate[1]) {
        ruleForm.value.validity_start = ruleForm.value.certificateDate[0]
        ruleForm.value.validity_end = ruleForm.value.certificateDate[1]
      }
      
      // 如果有新文件需要上传，先上传文件
      if(ruleForm.value.file1.length>0 && ruleForm.value.file1[0].status=='ready'){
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
  // 手动构建保存数据，避免JSON序列化问题
  const saveData = {
    file_name: ruleForm.value.file_name || '',
    certificate_no: ruleForm.value.certificate_no || '',
    file_type: ruleForm.value.file_type || '',
    validity_start: ruleForm.value.validity_start || '',
    validity_end: ruleForm.value.validity_end || '',
    library: route.query.id,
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
  file_name: [
    { required: true, message: '请输入文件名称', trigger: 'blur' },
    // { min: 1, max: 20, message: '', trigger: 'blur' },
  ],
  certificate_no: [
    { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  file_type: [
    { required: true, message: '请输入证书类型', trigger: 'blur' },
    { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  certificateDate: [
    { required: true, message: '请选择资质有效期', trigger: 'blur' },
    {
      validator: (rule, value, callback) => {
        if (value && Array.isArray(value) && value.length === 2) {
          // 由于组件已设置value-format="YYYY-MM-DD"，可以直接比较字符串
          if (value[0] === value[1]) {
            callback(new Error('不允许选择同一天'));
          } else {
            callback();
          }
        } else {
          callback();
        }
      },
      trigger: 'change'
    }
  ],
  file1:[
     { required: true, message: '请上传企业资质证书', trigger: 'blur' },

  ],
  // category:[
  //   { required: true, message: '请输入专利用途', trigger: 'blur' },
  //   { min: 1, max: 99, message: '', trigger: 'blur' },
  // ],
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
