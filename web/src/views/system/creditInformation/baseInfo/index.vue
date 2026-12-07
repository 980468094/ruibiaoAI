<template>
  <div class="company-info-page">
    <el-form
      ref="ruleFormRef"
      :model="ruleForm"
      :rules="rules"
      label-width="120px"
      class="company-form"
      :size="formSize"
      label-position="top"
      status-icon
    >
      <section class="company-panel company-overview">
        <el-row :gutter="24">
          <el-col :xs="24" :lg="8">
            <div class="section-title">营业执照</div>
            <el-form-item prop="license_image1" class="license-form-item">
              <el-upload
                :auto-upload="false"
                v-model:file-list="ruleForm.license_image1"
                ref="uploadRef"
                :disabled="disabled"
                accept=".png, .jpg, .bmp, .pdf"
                :headers="upload.headers"
                :action="upload.url"
                class="upload-demo"
                drag
                list-type="picture"
                :limit="1"
                :on-success="handleFileSuccess"
                :on-error="handleFileError"
                :on-exceed="handleExceed"
                :on-change="handleFileChange"
                :on-remove="handleRemoveFile"
                :on-preview="previewFile"
                :before-upload="handleBeforeUpload"
              >
                <template #file="{ file }">
                  <div class="file-item" @click.stop="previewFile(file)">
                    <img :src="file.url" alt="营业执照" class="preview-image">
                    <span class="file-name">{{ file.name }}</span>
                    <el-button
                      v-show="!disabled"
                      type="text"
                      size="small"
                      class="delete-btn"
                      @click.stop="handleRemoveFile(file)"
                    >
                      删除
                    </el-button>
                  </div>
                </template>
                <div v-if="ruleForm.license_image1.length === 0" class="el-upload-dragger1">
                  <el-icon class="el-icon--upload upload-icon"><upload-filled /></el-icon>
                  <div class="upload-title">上传营业执照</div>
                  <div class="upload-tip">
                    支持 png、jpg、bmp、pdf，文件大小不超过 100M
                  </div>
                </div>
              </el-upload>
            </el-form-item>
          </el-col>

          <el-col :xs="24" :lg="16">
            <div class="section-title">工商信息</div>
            <el-row :gutter="20">
              <el-col :xs="24" :md="12">
                <el-form-item label="企业名称" prop="company_name">
                  <el-input :disabled="disabled" v-model="ruleForm.company_name" placeholder="请输入企业名称" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="统一信用代码" prop="unified_social_credit_code">
                  <el-input :disabled="disabled" v-model="ruleForm.unified_social_credit_code" placeholder="请输入统一信用代码" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="法人" prop="legal_person">
                  <el-input :disabled="disabled" v-model="ruleForm.legal_person" placeholder="请输入法定代表人" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="企业类型" prop="enterprise_type">
                  <el-select :disabled="disabled" v-model="ruleForm.enterprise_type" placeholder="请选择企业类型">
                    <el-option label="国有企业" value="1"></el-option>
                    <el-option label="有限责任公司" value="2"></el-option>
                    <el-option label="私营企业" value="3"></el-option>
                    <el-option label="联营企业" value="4"></el-option>
                    <el-option label="外商投资企业" value="5"></el-option>
                    <el-option label="集体所有制" value="6"></el-option>
                    <el-option label="个人独资企业" value="7"></el-option>
                    <el-option label="股份有限公司" value="8"></el-option>
                    <el-option label="有限合伙企业" value="9"></el-option>
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="成立时间" prop="established_at">
                  <el-date-picker
                    v-model="ruleForm.established_at"
                    type="date"
                    :disabled="disabled"
                    start-placeholder="年-月-日"
                    end-placeholder="年-月-日"
                    format="YYYY-MM-DD"
                    value-format="YYYY-MM-DD"
                    placeholder="请选择成立时间"
                  />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :md="12">
                <el-form-item label="注册资本（万元）" prop="registered_capital_10k">
                  <el-input :disabled="disabled" v-model="ruleForm.registered_capital_10k" placeholder="请输入注册资本" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="企业住所" prop="company_address">
                  <el-input :disabled="disabled" v-model="ruleForm.company_address" placeholder="请输入企业住所" />
                </el-form-item>
              </el-col>
            </el-row>
          </el-col>
        </el-row>
      </section>

      <section class="company-panel">
        <div class="section-title">账户信息</div>
        <el-row :gutter="20">
          <el-col :xs="24" :md="12">
            <el-form-item label="开户银行" prop="bank_name">
              <el-input :disabled="disabled" v-model="ruleForm.bank_name" placeholder="请输入开户银行" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="12">
            <el-form-item label="开户账号" prop="bank_account">
              <el-input :disabled="disabled" v-model="ruleForm.bank_account" placeholder="请输入开户账号" />
            </el-form-item>
          </el-col>
        </el-row>
      </section>

      <section class="company-panel">
        <div class="section-title">经营范围</div>
        <el-form-item prop="business_scope" class="scope-form-item">
          <el-input
            :disabled="disabled"
            type="textarea"
            show-word-limit
            rows="5"
            v-model="ruleForm.business_scope"
            placeholder="请输入经营范围"
          />
        </el-form-item>
      </section>
    </el-form>

    <div class="form-actions">
      <el-button type="primary" @click="submitForm(ruleFormRef)" v-if="!disabled&&auth('company-info:Create')">保存</el-button>
      <el-button type="primary" @click="updata()" v-if="disabled&&auth('company-info:Update')">编辑</el-button>
      <el-button type="danger" plain @click="delObj()" v-if="ruleForm.id&&auth('company-info:Delete')">删除</el-button>
    </div>

    <FilePreview
      v-model="previewDialogVisible"
      :file-data="currentPreviewFile"
      :title="previewTitle"
      @close="handlePreviewClose"
    />
  </div>
</template>

<script setup lang="ts">
import { GetObj,DelObj, Rename,AddObj,DelFile, OcrBusinessLicense} from './api';
import { UploadFilled,Calendar  } from '@element-plus/icons-vue'
import { reactive, ref, onMounted } from 'vue'
import FilePreview from '/@/components/FilePreview/index.vue';
import { ElMessage,ElMessageBox, ElLoading } from 'element-plus'
import { getBaseURL } from '/@/utils/baseUrl'
import type { FormInstance, FormRules,UploadFile,UploadInstance, UploadUserFile, File } from 'element-plus'
import { useRouter } from 'vue-router'
import { auth } from '/@/utils/authFunction';
import { Session } from '/@/utils/storage';
const router = useRouter()
const id = router.currentRoute.value.query.id
const disabled = ref(false)
const license_image = ref('')
const baseURL = import.meta.env.VITE_API_URL;
// 初始化时调用GetObj方法

// 预览相关状态
const previewDialogVisible = ref(false);
const currentPreviewFile = ref<any>(null);
const previewTitle = ref('文件预览');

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
        name: file.name || '营业执照',
        id: file_id.value
      };
    }  else {
      ElMessage.warning('无法预览此文件');
      return;
    }
    
    previewTitle.value = file.name || '营业执照预览';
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
onMounted(async () => {
  // if (id) {
  //     const res = await GetObj(id)
  //     if (res.code === 2000) {
  //       // 将获取到的数据填充到表单中
  //       Object.assign(ruleForm, res.data)
  //       // // 处理日期格式
  //       // if (res.data.established_at) {
  //       //   ruleForm.established_at = new Date(res.data.established_at)
  //       // }
  //       // 处理营业执照图片（如果有） 
  //       if (res.data.license_image) {
  //         ruleForm.license_image1 = [{ name: '营业执照', url: res.data.license_image }]
  //         license_image.value = res.data.license_image
  //       }
  //       disabled.value = true
  //     }
    
  // }
})

 const upload = {
        headers: { Authorization: 'JWT ' + Session.get('token') },
        // 上传的地址
        url: getBaseURL() + 'api/system/file/'
  }

// 检查是否为图片文件
const isImage = (file: any) => {
  // 如果有type属性且是图片类型，则直接返回true
  if (file.raw && file.raw.type.startsWith('image/')) {
    return true;
  }
  // 如果没有raw或type不是图片，则从url或name中检查文件扩展名
  const fileName = file.url || file.name || '';
  const imageExtensions = /\.(png|jpg|jpeg|bmp|gif|svg)$/i;
  return imageExtensions.test(fileName);
};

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

  // 如果MIME类型检查通过，但扩展名不匹配，也视为无效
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
      ruleForm.license_image1 = fileList.filter(item => item.uid !== file.uid);
    } else {
      // 校验通过，自动触发上传（后续会自动调用OCR识别）
      isUploading.value = false
      uploadRef.value!.submit()
    }
  }
};
const updata = function() {
  disabled.value = false
}
// 初始化函数，调用GetObj方法获取数据
const initData = async () => {
  if (id) {
      const res = await GetObj(id)
      if (res.data && res.data.length > 0) {
        // 填充表单数据
        Object.assign(ruleForm, res.data[0])
        // 如果有已上传的营业执照，转换为upload组件需要的格式
        if (res.data[0].file_list) {
          ruleForm.license_image1 = [{
            name: '营业执照',
            url:res.data[0].file_list.url ?res.data[0].file_list.url :res.data[0].file_list.file_url
          }] 
          file_id.value = res.data[0].file_list.id
        } else {
          // 无营业执照时仅重置图片字段，不覆盖已拉取到的工商字段（自动填充场景）
          ruleForm.license_image1 = []
          file_id.value = null
        }
        // CompanyInfo 记录存在时表单默认只读，避免误改
        disabled.value = !auth('company-info:Update')
      } else {
        // 数据获取失败或返回空数据时，重置表单
        resetFormData()
        // 数据获取失败时保持表单可编辑
        disabled.value = false
      }
  } else {
    // 没有ID时保持表单可编辑
    disabled.value = false
  }
}

// 手动重置表单数据函数
const resetFormData = () => {
  // 重置ruleForm的所有字段
  Object.assign(ruleForm, {
    company_name: '',
    unified_social_credit_code: '',
    enterprise_type: '',
    established_at: '',
    license_image1: [],
    legal_person: '',
    company_address: '',
    registered_capital_10k: '',
    bank_name: '',
    bank_account: '',
    business_scope: '',
    file_list: {}
  })
  // 重置文件ID
  file_id.value = null
}

// 在组件挂载时调用初始化函数
initData()
interface RuleForm {
  id?: string
  company_name: string
  unified_social_credit_code: string
  enterprise_type: string
  established_at: Date
  license_image1: UploadUserFile[],
  legal_person: string
  company_address: string
  registered_capital_10k: string
  bank_name: string
  bank_account: string
  business_scope: string
}
const file_id = ref(null)
const handleFileSuccess=async function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    try {
      const fileId = response.data.id;
      file_id.value = response.data.id;

      if (!fileId) {
        throw new Error('文件上传成功但未返回id');
      }

      // 调用OCR识别营业执照
      const loadingInstance = ElLoading.service({
        lock: true,
        text: '正在识别营业执照，请稍候...',
        background: 'rgba(0, 0, 0, 0.5)'
      })

      try {
        const ocrRes = await OcrBusinessLicense(fileId)
        loadingInstance.close()

        if (ocrRes.code === 2000 && ocrRes.data) {
          const ocrData = ocrRes.data
          // 将OCR识别结果填充到表单（字段与CompanyInfo模型一致）
          if (ocrData.company_name) ruleForm.company_name = ocrData.company_name
          if (ocrData.unified_social_credit_code) ruleForm.unified_social_credit_code = ocrData.unified_social_credit_code
          if (ocrData.legal_person) ruleForm.legal_person = ocrData.legal_person
          if (ocrData.enterprise_type) ruleForm.enterprise_type = ocrData.enterprise_type
          if (ocrData.established_at) ruleForm.established_at = ocrData.established_at
          if (ocrData.registered_capital_10k) ruleForm.registered_capital_10k = ocrData.registered_capital_10k
          if (ocrData.company_address) ruleForm.company_address = ocrData.company_address
          if (ocrData.bank_name) ruleForm.bank_name = ocrData.bank_name
          if (ocrData.bank_account) ruleForm.bank_account = ocrData.bank_account
          if (ocrData.business_scope) ruleForm.business_scope = ocrData.business_scope

          ElMessage({ type: 'success', message: '营业执照识别完成，请核对信息后点击保存' })
        } else {
          ElMessage({ type: 'warning', message: ocrRes.msg || '识别完成但未获取到有效数据，请手动填写' })
        }
      } catch (ocrError: any) {
        loadingInstance.close()
        console.error('OCR识别失败:', ocrError)
        ElMessage({ type: 'warning', message: '自动识别失败，请手动填写企业信息' })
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
      })
    }
  }else{
    ElMessage({
      type: 'error',
      message: response.msg || '上传失败'
    })
    fileList[0].status = 'ready'
  }
}

// 处理上传错误（网络错误、请求超时等）
const handleFileError=function (err:any, file:any, fileList:any) {
  ElMessage({
    type: 'error',
    message: '上传失败，请检查网络连接或稍后重试'
  })
}

// 处理文件超出限制数量的情况
const handleExceed=function (files:any, fileList:any) {
  ElMessage({
    type: 'warning',
    message: `当前限制上传1个文件，本次选择了${files.length}个文件`
  })
}

const formSize = ref('default')
const ruleFormRef = ref<FormInstance>()
const ruleForm = reactive<RuleForm>({
   company_name: '',
  unified_social_credit_code: '',
  enterprise_type: '',
  established_at: '',
  license_image1: [],
  legal_person: '',
  company_address: '',
  registered_capital_10k: '',
  bank_name: '',
  bank_account: '',
  business_scope: '',
  file_list:{}
})

const rules = reactive<FormRules<RuleForm>>({
  company_name: [
    { required: true, message: '请输入企业名称', trigger: 'blur' },
  ],
  unified_social_credit_code: [
    { required: true, message: '请输入统一信用代码', trigger: 'blur' },
    { 
      pattern: /^[A-Z0-9]{18}$/, 
      message: '统一信用代码必须为18位数字或大写字母', 
      trigger: 'blur' 
    }
  ],
  legal_person: [
    { required: true, message: '请输入法人', trigger: 'blur' },
  ],
  enterprise_type: [
    { required: true, message: '请选择企业类型', trigger: 'blur' },
  ],
  established_at: [
    { required: true, message: '请选择企业类型', trigger: 'blur' },
  ],
  license_image1: [
    { required: true, message: '请上传营业执照', trigger: 'blur' },
  ]
})


const uploadRef = ref<UploadInstance>();
const isUploading = ref(false)

const submitForm = async (formEl: FormInstance | undefined) => {

  if (!formEl) return

  try {
    const valid = await formEl.validate()

    if (valid) {

      // 如果文件正在上传或OCR识别中，提示等待
      if (ruleForm.license_image1.length > 0 &&
          (ruleForm.license_image1[0].status === 'uploading' || ruleForm.license_image1[0].status === 'ready')) {
        ElMessage({ type: 'warning', message: '营业执照正在上传或识别中，请稍候...' })
        return
      }

      // 直接保存表单数据
      await saveFormData()
    }
  } catch (error) {
  }
}

// 保存表单数据的函数
const saveFormData = async () => {
  // 统一使用Rename方法提交表单数据
   const saveData = {
      ...ruleForm,
      library:id,
      file_list: file_id.value
    };
  let res:any = {}
  if(ruleForm.id){
   
    res = await Rename(saveData,ruleForm.id)
    if(file_id.value !== ruleForm.file_list.id) DelFile(ruleForm.file_list.id)
  } else {
    res = await AddObj(saveData,id) 
  }
  
    if (res && res.code === 2000) {
      ElMessage({ type: 'success', message: '更新成功' })
      initData()
      disabled.value = true
    } else {
      // ElMessage({ type: 'error', message: (res && res.msg) || '更新失败' })
    }
}

// 处理删除文件
const handleRemoveFile = (file: UploadUserFile) => {

  file_id.value = null
  const index = ruleForm.license_image1.findIndex(f => f.uid === file.uid);
  if (index !== -1) {
    ruleForm.license_image1.splice(index, 1);
  }

};

// 删除企业信息
const delObj = async () => {
  if (ruleForm.id) {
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
     const res = await DelObj(ruleForm.id)
      if (res.code == 2000) {
        // 删除成功后，重新从后端获取数据
         initData()  
        ElMessage({
          type: 'success',
          message: '删除成功'
        });
      }
    } catch (error) {
      console.error('删除知识库失败:', error);
      // ElMessage({
      //   type: 'error',
      //   message: '删除失败，请重试'
      // });
    }
  }).catch(() => {
    // 用户取消删除
  })
  }
}

</script>

<style lang="scss" scoped>

.company-info-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 8px 4px 20px;
}

.company-form {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.company-panel {
  padding: 22px;
  border: 1px solid #e5eaf3;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 28px rgba(25, 39, 52, 0.05);
}

.company-overview {
  padding-bottom: 10px;
}

.section-title {
  margin-bottom: 18px;
  color: #1f2937;
  font-size: 16px;
  font-weight: 600;
  line-height: 24px;
}

.company-form :deep(.el-form-item) {
  margin-bottom: 20px;
}

.company-form :deep(.el-form-item__label) {
  color: #475569;
  font-weight: 500;
}

.company-form :deep(.el-input__wrapper),
.company-form :deep(.el-textarea__inner),
.company-form :deep(.el-select__wrapper) {
  border-radius: 6px;
}

.company-form :deep(.el-select),
.company-form :deep(.el-date-editor.el-input),
.company-form :deep(.el-date-editor.el-input__wrapper) {
  width: 100%;
}

.license-form-item,
.scope-form-item {
  margin-bottom: 0 !important;
}

.upload-demo {
  position: relative;
  width: 100%;
}

.upload-demo :deep(.el-upload),
.upload-demo :deep(.el-upload-dragger) {
  width: 100%;
}

.upload-demo :deep(.el-upload-dragger) {
  height: auto;
  padding: 0;
  border: 0;
  background: transparent;
}

.el-upload-dragger1 {
  min-height: 320px;
  padding: 24px;
  border: 1px dashed #b8c4d8;
  border-radius: 8px;
  background: linear-gradient(180deg, #f8fbff 0%, #f3f7fc 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  text-align: center;
}

.upload-icon {
  color: #2563eb;
  font-size: 34px;
}

.upload-title {
  color: #1d4ed8;
  font-size: 16px;
  font-weight: 600;
  line-height: 22px;
}

.upload-tip {
  max-width: 280px;
  color: #64748b;
  font-size: 13px;
  line-height: 20px;
}

.upload-demo .el-upload-list {
  margin-bottom: 0;
}

.upload-demo:has(.el-upload-list__item) .el-upload-dragger1,
.upload-demo:has(.el-upload-list__item) :deep(.el-upload-dragger) {
  display: none !important;
}

.file-item {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 320px;
  padding: 18px;
  border: 1px solid #dce4ef;
  border-radius: 8px;
  background: #f8fafc;
  cursor: pointer;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.file-item:hover {
  border-color: #93c5fd;
  box-shadow: 0 14px 30px rgba(37, 99, 235, 0.12);
  transform: translateY(-1px);
}

.preview-image {
  width: 100%;
  max-height: 236px;
  object-fit: contain;
  margin-bottom: 14px;
}

.file-name {
  max-width: 100%;
  color: #334155;
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.delete-btn {
  position: absolute;
  top: 12px;
  right: 12px;
  padding: 0;
}

.delete-btn:hover {
  color: #dc2626;
}

.form-actions {
  display: flex;
  justify-content: center;
  gap: 12px;
  padding: 2px 0 6px;
}

.form-actions :deep(.el-button) {
  min-width: 96px;
}

@media (max-width: 991px) {
  .company-panel {
    padding: 18px;
  }

  .el-upload-dragger1,
  .file-item {
    min-height: 260px;
  }
}
</style>
