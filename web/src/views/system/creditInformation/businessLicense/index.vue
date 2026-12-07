<template>

	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding">
      <template #actionbar-right>
        <fs-button type="primary" @click="showDialog" v-if="auth('qualifications:Create')">新增</fs-button>
      </template>
     <template #cell-rowHandle-left="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,true)" style="font-size: 14px;padding: 0px;">详情</el-button
        >
      </template>
      <template #cell-rowHandle-middle="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,false)" style="font-size: 14px;padding: 0px;" v-auth="'qualifications:Update'">编辑</el-button
        >
      </template>
      <template #cell-rowHandle-right="scope">
        <el-button class="row-handle-btn" type="danger" link size="small" :title="scope.row.id"
          @click="delObj(scope.row.id)" style="font-size: 14px;padding: 0px;" v-auth="'qualifications:Delete'">删除</el-button
        >
      </template>
		</fs-crud>

		<!-- <permission ref="rolePermission"></permission> -->

	</fs-page>


  <el-dialog class="credit-edit-dialog" v-model="dialogFormVisible" :title="title" width="900">
    <p class="credit-subtitle">用于商务标「企业资质」章节的资格证明</p>

	<el-form ref="ruleFormRef" label-position="top" :model="ruleForm" :rules="rules" class="credit-edit-form">
	  <div class="credit-split" :class="{ 'is-empty': ruleForm.certificate_file1.length === 0 && !ruleForm.id }">
	    <!-- 左栏：凭证原件 -->
	    <aside class="credit-evidence">
	      <div class="credit-section-title">凭证</div>
	      <el-form-item prop="certificate_file1" class="credit-upload">
	        <el-upload
	          :auto-upload="false"
	          v-model:file-list="ruleForm.certificate_file1"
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
	                <img v-if="file.url && isImage(file)" :src="file.url" alt="资质证书" class="credit-file__img">
	                <div v-else class="credit-file__fallback">{{ file.name }}</div>
	              </div>
	              <div class="credit-file__name"><span>{{ file.name }}</span></div>
	              <div class="credit-file__tools" v-if="title !== '资质详情'">
	                <button type="button" class="credit-file__tool" title="预览" aria-label="预览资质证书"
	                  @click.stop="previewFile(file)">
	                  <el-icon><ZoomIn /></el-icon>
	                </button>
	                <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除资质证书"
	                  @click.stop="handleRemoveFile(file)">
	                  <el-icon><Delete /></el-icon>
	                </button>
	              </div>
	            </div>
	          </template>

	          <div v-if="ruleForm.certificate_file1.length === 0" class="credit-drop">
	            <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
	            <div class="credit-drop__title">上传资质证书</div>
	            <div class="credit-drop__hint">支持 png / jpg / bmp / pdf，单个文件不超过 100MB</div>
	            <div class="credit-drop__note">上传后自动识别，可人工核对修改</div>
	          </div>
	        </el-upload>
	      </el-form-item>
	    </aside>

	    <!-- 右栏：著录信息 -->
	    <section class="credit-record">
	      <div class="credit-section-title">著录信息</div>
	      <div class="credit-grid">
	        <el-form-item label="证书名称" prop="name">
	          <el-input :disabled="disabled" v-model="ruleForm.name" placeholder="请输入证书名称" />
	        </el-form-item>
	        <el-form-item label="证书编号" prop="number" class="field-code">
	          <el-input :disabled="disabled" v-model="ruleForm.number" placeholder="请输入证书编号" />
	        </el-form-item>
	        <el-form-item label="证书类型" prop="q_type">
	          <el-input :disabled="disabled" v-model="ruleForm.q_type" placeholder="请输入证书类型" />
	        </el-form-item>
	        <el-form-item label="证书状态" prop="status">
	          <el-select :disabled="disabled" v-model="ruleForm.status" placeholder="请选择证书状态">
	            <el-option label="有效" value="1"></el-option>
	            <el-option label="过期" value="2"></el-option>
	            <el-option label="吊销" value="3"></el-option>
	          </el-select>
	        </el-form-item>
	        <el-form-item label="资质有效期" prop="certificateDate" class="is-wide">
	          <div class="credit-field-stack">
	            <el-checkbox v-model="ruleForm.isPermanent" :disabled="disabled" @change="handlePermanentChange">长期有效</el-checkbox>
	            <el-date-picker
	              v-model="ruleForm.certificateDate"
	              type="daterange"
	              :disabled="disabled || ruleForm.isPermanent"
	              range-separator="-"
	              start-placeholder="年-月-日"
	              end-placeholder="年-月-日"
	              format="YYYY-MM-DD"
	              value-format="YYYY-MM-DD"
	              @change="handleDateChange"
	            />
	          </div>
	        </el-form-item>
	        <el-form-item label="资质用途" class="is-wide">
	          <el-input :disabled="disabled" type="textarea" show-word-limit rows="3" v-model="ruleForm.purpose" placeholder="请输入资质用途" />
	        </el-form-item>
	      </div>
	    </section>
	  </div>
	</el-form>

	<template #footer>
	  <div class="credit-actions">
	    <el-button @click="dialogFormVisible = false">取消</el-button>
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
import { Session } from '/@/utils/storage';
import { auth } from '/@/utils/authFunction';
import { Rename, AddObj,DelObj, OcrQualification } from './api';
import { DelFile } from '../baseInfo/api';
import { ElMessage, ElMessageBox, ElLoading } from 'element-plus'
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
import { a } from 'vxe-table';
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

 const upload = {
        headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
        url: getBaseURL() + 'api/system/file/'
  }

// 处理文件上传前的格式和大小校验
const handleBeforeUpload = (file: UploadUserFile) => {
  // 检查文件大小
  const isLt100MB = file.size! / 1024 / 1024 < 100;
  if (!isLt100MB) {
    ElMessage({
      type: 'error',
      message: '上传文件大小不能超过100MB!'
    });
    return false;
  }

  // 允许的文件类型
  const allowedTypes = ['image/png', 'image/jpg', 'image/jpeg', 'image/bmp', 'application/pdf'];
  const allowedExtensions = /\.(png|jpg|jpeg|bmp|pdf)$/i;

  // 检查文件的MIME类型和扩展名
  const isTypeAllowed = file.raw && allowedTypes.includes(file.raw.type);
  const isExtensionAllowed = allowedExtensions.test(file.name!);

  // 检查文件类型和扩展名
  if (file.raw && !isTypeAllowed) {
    ElMessage({
      type: 'error',
      message: '仅支持png、jpg、bmp图片格式和PDF文件!'
    });
    return false;
  }

  if (!isExtensionAllowed) {
    ElMessage({
      type: 'error',
      message: '仅支持png、jpg、bmp图片格式和PDF文件!'
    });
    return false;
  }

  return true;
};

// 使用on-change事件处理文件选择时的校验，校验通过后自动上传
const handleFileChange = (file: UploadUserFile, fileList: UploadUserFile[]) => {
  // 只处理添加的文件
  if (file.status === 'ready') {
    // 调用上传前的校验
    const isValid = handleBeforeUpload(file);
    if (!isValid) {
      // 从文件列表中移除无效文件
      ruleForm.value.certificate_file1 = fileList.filter(item => item.uid !== file.uid);
    } else {
      // 校验通过，自动触发上传（后续会自动调用OCR识别）
      isUploading.value = false
      uploadRef.value!.submit()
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
      // 尝试从certificate_file1中获取文件ID
      const fileInfo = ruleForm.value.certificate_file1?.[0];
      currentPreviewFile.value = {
        url: file.url,
        name: file.name || '资质证书',
        id: fileInfo?.id || file_id.value
      };
    } else {
      ElMessage.warning('无法预览此文件');
      return;
    }

    previewTitle.value = file.name || '资质证书预览';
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
    ruleForm.value.certificate_file1 = ruleForm.value.certificate_file1.filter(item => item.uid !== file.uid);
    // 如果是已上传的文件，清除对应的证书文件路径
    if (file.url && certificate_file1.value) {
      certificate_file1.value = '';
    }
    ElMessage.success('文件已删除');
  } catch (error) {
    console.error('删除文件失败:', error);
    ElMessage.error('删除文件失败');
  }
};

// 处理长期有效勾选
const handlePermanentChange = () => {
  if (ruleForm.value.isPermanent) {
    // 当前日期
    const currentDate = new Date();
    // 100年后的日期
    const hundredYearsLater = new Date();
    hundredYearsLater.setFullYear(currentDate.getFullYear() + 100);
    
    // 格式化日期为YYYY-MM-DD
    const formatDate = (date: Date) => {
      return date.toISOString().split('T')[0];
    };
    
    const startDate = formatDate(currentDate);
    const endDate = formatDate(hundredYearsLater);
    
    ruleForm.value.certificateDate = [startDate, endDate];
    ruleForm.value.valid_from = startDate;
    ruleForm.value.valid_to = endDate;
  } else {
    // 取消勾选时，清空日期范围
    ruleForm.value.certificateDate = [];
    ruleForm.value.valid_from = '';
    ruleForm.value.valid_to = '';
  }
};

// 处理日期范围变化
const handleDateChange = (val: string[]) => {
  if (val && val.length > 0) {
    ruleForm.value.valid_from = val[0];
    ruleForm.value.valid_to = val[1];
    // 如果选择了日期，自动取消长期有效
    ruleForm.value.isPermanent = false;
  }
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
  
let drawerVisible = ref(false);
let roleId = ref(null);
let roleName = ref(null);

const size = ref<'default' | 'large' | 'small'>('default')

const rolePermission = ref();
// crud组件的ref
const crudRef = ref();
// crud 配置的ref
const crudBinding = ref();
const certificate_file1 = ref<UploadUserFile[]>([])
const dialogFormVisible = ref(false);
const certificate_file = ref('')
interface RuleForm {
  id?: string
  name: string
  number: string
  certificateDate?: string[]
  purpose: string
  valid_from: string
  valid_to: string
  q_type: string
  status: string
  certificate_file1: UploadUserFile[],
  isPermanent: boolean,
}
const ruleFormRef = ref<FormInstance>()
let ruleForm = ref<RuleForm>({
	name: '',
  number: '', 
  purpose: '',
  q_type: '',
  certificate_file1: [],
  certificateDate: [],
  status: '',
  valid_from: '',
  valid_to: '',
  isPermanent: false
})
const file_id = ref(null)
const handleFileSuccess= async function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    try {
      const fileId = response.data.id;
      file_id.value = response.data.id;

      if (!fileId) {
        throw new Error('文件上传成功但未返回id');
      }

      // 调用OCR识别资质证书
      const loadingInstance = ElLoading.service({
        lock: true,
        text: '正在识别资质证书，请稍候...',
        background: 'rgba(0, 0, 0, 0.5)'
      })

      try {
        const ocrRes = await OcrQualification(fileId)
        loadingInstance.close()

        if (ocrRes.code === 2000 && ocrRes.data) {
          const ocrData = ocrRes.data
          // 将OCR识别结果填充到表单（字段与Qualification模型一致）
          if (ocrData.name) ruleForm.value.name = ocrData.name
          if (ocrData.number) ruleForm.value.number = ocrData.number
          if (ocrData.q_type) ruleForm.value.q_type = ocrData.q_type
          if (ocrData.status) ruleForm.value.status = ocrData.status
          if (ocrData.purpose) ruleForm.value.purpose = ocrData.purpose

          // 处理有效期日期
          if (ocrData.valid_from) ruleForm.value.valid_from = ocrData.valid_from
          if (ocrData.valid_to) ruleForm.value.valid_to = ocrData.valid_to
          if (ocrData.valid_from && ocrData.valid_to) {
            ruleForm.value.certificateDate = [ocrData.valid_from, ocrData.valid_to]
            ruleForm.value.isPermanent = false
          }

          ElMessage({ type: 'success', message: '资质证书识别完成，请核对信息后点击保存' })
        } else {
          ElMessage({ type: 'warning', message: ocrRes.msg || '识别完成但未获取到有效数据，请手动填写' })
        }
      } catch (ocrError: any) {
        loadingInstance.close()
        console.error('OCR识别失败:', ocrError)
        ElMessage({ type: 'warning', message: '自动识别失败，请手动填写资质信息' })
      }

      // 如果是保存流程，执行数据保存
      if (isUploading.value) {
        await saveFormData()
        isUploading.value = false
      }

    } catch (error: any) {
      console.error('处理失败:', error)
      ElMessage({
        type: 'error',
        message: error.message || '处理失败'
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
const title = ref('新增资质')
const showDialog = () =>{
	dialogFormVisible.value = true;
  disabled.value = false
  title.value = '新增资质'
  ruleForm.value = {
    name: '',
    number: '', 
    purpose: '',
    q_type: '',
    certificate_file1: [],
    certificateDate: [],
    status: '',
    valid_from: '',
    valid_to: '',
    isPermanent: false,
    file_list:{}
  }
	
}

const handleDetail = async (row: any, flag: boolean) => {
  // 创建row对象的深拷贝，避免直接修改原始数据
  ruleForm.value = { ...row };

  // 安全地处理证书文件显示
  if (ruleForm.value.file_list) {
    ruleForm.value.certificate_file1 = [{
      name: '资质证明',
      url: ruleForm.value.file_list.url ? ruleForm.value.file_list.url : ruleForm.value.file_list.file_url,
      id: ruleForm.value.file_list.id,
      status: 'success',
      mime_type: ruleForm.value.file_list.mime_type
    }];
    file_id.value = ruleForm.value.file_list.id
    certificate_file1.value =  ruleForm.value.file_list;
  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.certificate_file1 = [];
    certificate_file1.value = '';
  }
  
  // 设置对话框标题和禁用状态
  title.value = flag ? '资质详情' : '资质编辑';
  disabled.value = flag;
  
  // 安全地处理日期范围显示
  if (ruleForm.value.valid_from && ruleForm.value.valid_to) {
    ruleForm.value.certificateDate = [ruleForm.value.valid_from, ruleForm.value.valid_to];
    // 判断是否为长期有效（当前时间到100年后）
    const currentDate = new Date();
    const hundredYearsLater = new Date();
    hundredYearsLater.setFullYear(currentDate.getFullYear() + 100);
    
    const startDate = new Date(ruleForm.value.valid_from);
    const endDate = new Date(ruleForm.value.valid_to);
    
    // 检查是否为当前时间到100年后
    if (startDate.toDateString() === currentDate.toDateString() && 
        endDate.getFullYear() === currentDate.getFullYear() + 100 &&
        endDate.getMonth() === currentDate.getMonth() &&
        endDate.getDate() === currentDate.getDate()) {
      ruleForm.value.isPermanent = true;
    } else {
      ruleForm.value.isPermanent = false;
    }
  } else {
    ruleForm.value.certificateDate = [];
    ruleForm.value.isPermanent = true;
  }
  
  // 显示对话框
  dialogFormVisible.value = true;
}
const uploadRef = ref<UploadInstance>()
const isUploading = ref(false)
const submitForm = async (formEl: FormInstance | undefined) => {
  if (!formEl) return

  try {
    const valid = await formEl.validate()

    if (valid) {
      // 处理日期格式
      if (ruleForm.value.certificateDate && ruleForm.value.certificateDate.length >= 2) {
        ruleForm.value.valid_from = ruleForm.value.certificateDate[0]
        ruleForm.value.valid_to = ruleForm.value.certificateDate[1]
      }

      // 如果文件正在上传或OCR识别中，提示等待
      if (ruleForm.value.certificate_file1.length > 0 &&
          (ruleForm.value.certificate_file1[0].status === 'uploading' || ruleForm.value.certificate_file1[0].status === 'ready')) {
        ElMessage({ type: 'warning', message: '证书文件正在上传或识别中，请稍候...' })
        return
      }

      await saveFormData()
    }
  } catch (error) {
  }
}
// 保存表单数据的函数
const saveFormData = async () => {
  // 统一使用Rename方法提交表单数据
  // 根据是否长期有效处理日期数据
  const saveData = {
      ...ruleForm.value,
      library: route.query.id,
      file_list: file_id.value,
      // 如果长期有效，清空日期字段
      valid_from: ruleForm.value.valid_from,
      valid_to: ruleForm.value.valid_to
    };
  let res:any = {}
  if(ruleForm.value.id){
   
    res = await Rename(saveData,ruleForm.value.id)
    if(file_id.value !== ruleForm.value.file_list.id) DelFile(ruleForm.value.file_list.id)
  
  } else {
    res = await AddObj(saveData, route.query.id)
  }
    if (res && res.code === 2000) {
      ElMessage({ type: 'success', message: '更新成功' })
      dialogFormVisible.value = false
      crudExpose.doRefresh()
    } else {
    //  ElMessage({ type: 'error', message: (res && res.msg) || '更新失败' })
    }
}
const handleDrawerOpen = (row: any) => {
	roleId.value = row.id;
	roleName.value = row.name;
	drawerVisible.value = true;
};

const rules = reactive<FormRules<RuleForm>>({
  name: [
    { required: true, message: '请输入证书名称', trigger: 'blur' },
    // { min: 1, max: 20, message: '', trigger: 'blur' },
  ],
  number: [
    { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  q_type: [
    { required: true, message: '请输入证书类型', trigger: 'blur' },
    { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  status: [
    { required: true, message: '请选择证书状态', trigger: 'blur' },
  ],
  certificateDate: [
    {
      required: true, // 保持必填标志显示
      validator: (rule, value, callback) => {
        // 如果选择了长期有效，直接通过验证
        if (ruleForm.value.isPermanent) {
          callback();
          return;
        }
        // 如果没有选择长期有效，检查是否选择了日期范围
        if (!value || !Array.isArray(value) || value.length < 2 || !value[0] || !value[1]) {
          callback(new Error('请选择资质有效期'));
          return;
        }
        // 检查是否选择了同一天
        const startDate = new Date(value[0]);
        const endDate = new Date(value[1]);
        const startDateStr = `${startDate.getFullYear()}-${String(startDate.getMonth() + 1).padStart(2, '0')}-${String(startDate.getDate()).padStart(2, '0')}`;
        const endDateStr = `${endDate.getFullYear()}-${String(endDate.getMonth() + 1).padStart(2, '0')}-${String(endDate.getDate()).padStart(2, '0')}`;
        
        if (startDateStr === endDateStr) {
          callback(new Error('不允许选择同一天'));
        } else {
          callback();
        }
      },
      trigger: ['blur', 'change']
    }
  ],
  certificate_file1:[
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
