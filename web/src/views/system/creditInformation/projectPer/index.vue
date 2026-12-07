<template>

	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding">
        <template #actionbar-right>
            <fs-button type="primary" @click="showDialog" v-if="auth('staff:Create')">新增</fs-button>
          </template>
			<!-- <template #cell_url="scope">
				<el-tag size="small">{{ scope.row.url }}</el-tag>
			</template> -->
     <template #cell-rowHandle-left="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,true)" style="font-size: 14px;padding: 0px;" v-auth="'staff:Retrieve'">详情</el-button
        >
      </template>
      <template #cell-rowHandle-middle="scope">
        <el-button class="row-handle-btn" type="text" size="small" :title="scope.row.id"
          @click="handleDetail(scope.row,false)" style="font-size: 14px;padding: 0px;" v-auth="'staff:Update'">编辑</el-button
        >
      </template>
      <template #cell-rowHandle-right="scope">
        <el-button class="row-handle-btn" type="danger" link size="small" :title="scope.row.id"
          @click="delObj(scope.row.id)" style="font-size: 14px;padding: 0px;" v-auth="'staff:Delete'">删除</el-button
        >
      </template>
		</fs-crud>

		<!-- <permission ref="rolePermission"></permission> -->

	</fs-page>


  <el-dialog class="credit-edit-dialog" v-model="dialogFormVisible" :title="title" width="1040" @close="handleCancel">
    <p class="credit-subtitle">用于商务标「项目人员」章节的人员资格证明</p>

    <el-form ref="ruleFormRef" label-position="top" :model="ruleForm" :rules="rules" class="credit-edit-form">
      <!-- 一、身份证件：人像面 + 国徽面并排 -->
      <div class="credit-section">
        <div class="credit-section-title">身份证件</div>
        <div class="credit-grid">
          <el-form-item label="上传身份证人像面" prop="id_card_front1" class="credit-upload">
            <el-upload
              v-model:file-list="ruleForm.id_card_front1"
              ref="idCardFrontUploadRef"
              :disabled="disabled"
              accept=".png, .jpg, .bmp"
              :headers="upload.headers"
              :action="upload.url"
              drag
              list-type="picture"
              :limit="1"
              :on-success="handleIdCardFrontSuccess"
              :before-upload="(file) => handleBeforeUpload(file, 'image')"
              :on-change="(file, fileList) => handleIdCardFrontChange(file, fileList)"
              :on-preview="(file) => previewFile(file)"
              :on-remove="(file, fileList) => handleRemoveFile(file, fileList, 'id_card_front1')"
            >
              <template #file="{ file }">
                <div class="credit-file" @click.stop="previewFile(file)">
                  <div class="credit-file__media">
                    <img v-if="file.url && isImage(file)" :src="file.url" alt="身份证人像面" class="credit-file__img">
                    <div v-else class="credit-file__fallback">{{ file.name }}</div>
                  </div>
                  <div class="credit-file__name"><span>{{ file.name }}</span></div>
                  <div class="credit-file__tools" v-if="title!=='人员详情'">
                    <button type="button" class="credit-file__tool" title="预览" aria-label="预览身份证人像面" @click.stop="previewFile(file)">
                      <el-icon><ZoomIn /></el-icon>
                    </button>
                    <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除身份证人像面" @click.stop="handleRemoveFile(file, null, 'id_card_front1')">
                      <el-icon><Delete /></el-icon>
                    </button>
                  </div>
                </div>
              </template>
              <div v-if="ruleForm.id_card_front1.length === 0" class="credit-drop">
                <img src="/src/assets/sfzrx.png" alt="身份证人像面示例" style="width: 200px; height: auto;" />
                <div class="credit-drop__title">点击上传或将文件拖放到此处</div>
                <div class="credit-drop__hint">必须为清晰、完整的彩色原件扫描件、数码照，或者电子营业执照仅支持 png、jpg、bmp的图片格式，图片大小不超过4M</div>
              </div>
            </el-upload>
          </el-form-item>

          <el-form-item label="上传身份证国徽面" prop="id_card_back1" class="credit-upload">
            <el-upload
              :auto-upload="false"
              v-model:file-list="ruleForm.id_card_back1"
              ref="idCardBackUploadRef"
              :disabled="disabled"
              accept=".png, .jpg, .bmp"
              :headers="upload.headers"
              :action="upload.url"
              drag
              list-type="picture"
              :limit="1"
              :on-success="handleIdCardBackSuccess"
              :before-upload="(file) => handleBeforeUpload(file, 'image')"
              :on-change="(file, fileList) => handleFileChange(file, fileList, 'image')"
              :on-preview="(file) => previewFile(file)"
              :on-remove="(file, fileList) => handleRemoveFile(file, fileList, 'id_card_back1')"
            >
              <template #file="{ file }">
                <div class="credit-file" @click.stop="previewFile(file)">
                  <div class="credit-file__media">
                    <img v-if="file.url && isImage(file)" :src="file.url" alt="身份证国徽面" class="credit-file__img">
                    <div v-else class="credit-file__fallback">{{ file.name }}</div>
                  </div>
                  <div class="credit-file__name"><span>{{ file.name }}</span></div>
                  <div class="credit-file__tools" v-if="title!=='人员详情'">
                    <button type="button" class="credit-file__tool" title="预览" aria-label="预览身份证国徽面" @click.stop="previewFile(file)">
                      <el-icon><ZoomIn /></el-icon>
                    </button>
                    <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除身份证国徽面" @click.stop="handleRemoveFile(file, null, 'id_card_back1')">
                      <el-icon><Delete /></el-icon>
                    </button>
                  </div>
                </div>
              </template>
              <div v-if="ruleForm.id_card_back1.length === 0" class="credit-drop">
                <img src="/src/assets/sfzgq.png" alt="身份证国徽面示例" style="width: 200px; height: auto;" />
                <div class="credit-drop__title">点击上传或将文件拖放到此处</div>
                <div class="credit-drop__hint">必须为清晰、完整的彩色原件扫描件、数码照，或者电子营业执照仅支持 png、jpg、bmp的图片格式，图片大小不超过4M</div>
              </div>
            </el-upload>
          </el-form-item>
        </div>
      </div>

      <!-- 二、基本信息 -->
      <div class="credit-section">
        <div class="credit-section-title">基本信息</div>
        <div class="credit-grid">
          <el-form-item label="姓名" prop="name">
            <el-input :disabled="disabled" v-model="ruleForm.name" placeholder="请输入姓名" />
          </el-form-item>
          <el-form-item label="身份证号" prop="id_number" class="field-code">
            <el-input :disabled="disabled" v-model="ruleForm.id_number" placeholder="请输入身份证号" />
          </el-form-item>
          <el-form-item label="性别">
            <el-select :disabled="disabled" v-model="ruleForm.gender" placeholder="请选择性别">
              <el-option label="男" value="1"></el-option>
              <el-option label="女" value="2"></el-option>
            </el-select>
          </el-form-item>
          <el-form-item label="职务" prop="position">
            <el-input :disabled="disabled" v-model="ruleForm.position" placeholder="请输入职务" />
          </el-form-item>
          <el-form-item label="联系方式" prop="phone">
            <el-input :disabled="disabled" v-model="ruleForm.phone" placeholder="请输入联系方式" />
          </el-form-item>
          <el-form-item label="职称" prop="title">
            <el-input :disabled="disabled" v-model="ruleForm.title" placeholder="请输入职称" />
          </el-form-item>
          <el-form-item label="属性" prop="bidder_identity">
            <el-select :disabled="disabled" v-model="ruleForm.bidder_identity" placeholder="请选择属性">
              <el-option label="人员" value="1"></el-option>
              <el-option label="授权代表" value="2"></el-option>
              <el-option label="法人" value="3"></el-option>
            </el-select>
          </el-form-item>
          <el-form-item label="是否可用" prop="is_enabled">
            <el-select :disabled="disabled" v-model="ruleForm.is_enabled" placeholder="请选择是否可用">
              <el-option label="是" :value="true"></el-option>
              <el-option label="否" :value="false"></el-option>
            </el-select>
          </el-form-item>
        </div>
      </div>

      <!-- 三、证件有效期 -->
      <div class="credit-section">
        <div class="credit-section-title">证件有效期</div>
        <div class="credit-grid">
          <el-form-item label="身份证有效期" prop="id_expiry">
            <el-date-picker
              v-model="ruleForm.id_expiry"
              type="daterange"
              :disabled="disabled"
              range-separator="-"
              start-placeholder="年-月-日"
              end-placeholder="年-月-日"
              format="YYYY-MM-DD"
              value-format="YYYY-MM-DD"
            />
          </el-form-item>
          <el-form-item label="社保有效期" prop="social_security">
            <el-date-picker
              v-model="ruleForm.social_security"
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
      </div>

      <!-- 四、附件：社保资料 + 职业证书并排 -->
      <div class="credit-section">
        <div class="credit-section-title">附件</div>
        <div class="credit-grid">
          <el-form-item label="上传社保资料" prop="social_security_file1" class="credit-upload">
            <el-upload
              :auto-upload="false"
              v-model:file-list="ruleForm.social_security_file1"
              ref="socialSecurityUploadRef"
              :disabled="disabled"
              accept=".png, .jpg, .bmp, .pdf"
              :before-upload="(file) => handleBeforeUpload(file, 'file')"
              :on-change="(file, fileList) => handleFileChange(file, fileList, 'file')"
              :headers="upload.headers"
              :action="upload.url"
              drag
              list-type="picture"
              :limit="1"
              :on-success="handleSocialSecuritySuccess"
              :on-preview="(file) => previewFile(file)"
              :on-remove="(file, fileList) => handleRemoveFile(file, fileList, 'social_security_file1')"
            >
              <template #file="{ file }">
                <div class="credit-file" @click.stop="previewFile(file)">
                  <div class="credit-file__media">
                    <img v-if="file.url && isImage(file)" :src="file.url" alt="社保资料" class="credit-file__img">
                    <div v-else class="credit-file__fallback">{{ file.name }}</div>
                  </div>
                  <div class="credit-file__name"><span>{{ file.name }}</span></div>
                  <div class="credit-file__tools" v-if="title!=='人员详情'">
                    <button type="button" class="credit-file__tool" title="预览" aria-label="预览社保资料" @click.stop="previewFile(file)">
                      <el-icon><ZoomIn /></el-icon>
                    </button>
                    <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除社保资料" @click.stop="handleRemoveFile(file, null, 'social_security_file1')">
                      <el-icon><Delete /></el-icon>
                    </button>
                  </div>
                </div>
              </template>
              <div v-if="ruleForm.social_security_file1.length === 0" class="credit-drop">
                <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
                <div class="credit-drop__title">点击上传或将文件拖放到此处</div>
                <div class="credit-drop__hint">必须为清晰、完整的彩色原件扫描件、数码照仅支持png、jpg、bmp图片格式和PDF文件，大小不超过100MB</div>
              </div>
            </el-upload>
          </el-form-item>

          <el-form-item label="上传职业证书" prop="certificate_files" class="credit-upload">
            <div class="credit-grid">
              <!-- 已上传/待上传证书卡片，沿用凭证卡样式 -->
              <div
                v-for="file in ruleForm.certificate_files"
                :key="file.uid"
                class="credit-file"
                :title="file.name"
                @click="previewFile(file)"
              >
                <div class="credit-file__media">
                  <img v-if="file.url && isImage(file)" :src="file.url" alt="职业证书" class="credit-file__img">
                  <div v-else class="credit-file__fallback">{{ file.name }}</div>
                </div>
                <div class="credit-file__name"><span>{{ file.name }}</span></div>
                <div class="credit-file__tools" v-if="title !== '人员详情'">
                  <button type="button" class="credit-file__tool" title="预览" aria-label="预览职业证书" @click.stop="previewFile(file)">
                    <el-icon><ZoomIn /></el-icon>
                  </button>
                  <button type="button" class="credit-file__tool is-danger" title="删除" aria-label="删除职业证书" @click.stop="handleRemoveFile(file, null, 'certificate_files')">
                    <el-icon><Delete /></el-icon>
                  </button>
                </div>
              </div>

              <!-- 上传入口，点击选择或拖拽继续上传 -->
              <el-upload
                v-if="!disabled"
                :auto-upload="false"
                v-model:file-list="ruleForm.certificate_files"
                ref="practiceCertificateUploadRef"
                accept=".png, .jpg, .bmp, .pdf"
                :before-upload="(file) => handleBeforeUpload(file, 'file')"
                :on-change="(file, fileList) => handleFileChange(file, fileList, 'file')"
                drag
                multiple
                show-file-list="false"
                :class="{ 'is-wide': ruleForm.certificate_files.length === 0 }"
              >
                <div class="credit-drop">
                  <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
                  <div class="credit-drop__title">{{ ruleForm.certificate_files.length ? '继续上传' : '上传证书' }}</div>
                  <div v-if="ruleForm.certificate_files.length === 0" class="credit-drop__hint">支持 png、jpg、bmp 图片格式和 PDF 文件，可多选，大小不超过100MB</div>
                </div>
              </el-upload>
            </div>
          </el-form-item>
        </div>
      </div>
    </el-form>

    <template #footer>
      <div class="credit-actions">
        <el-button @click="handleCancel" >取消</el-button>
        <el-button v-if="!disabled" type="primary" @click="submitForm(ruleFormRef)" >保存</el-button>
      </div>
    </template>
  </el-dialog>

    <!-- 文件预览组件 -->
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

import { Rename,AddObj,DelObj,ExtractIdCardInfo } from './api';
import { DelFile } from '../baseInfo/api';
import { ElMessage,ElMessageBox,ElLoading } from 'element-plus'
import { UploadUserFile, UploadInstance } from 'element-plus'
import { Plus, Delete, ZoomIn, UploadFilled } from '@element-plus/icons-vue'
import { useExpose, useCrud } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import _ from "lodash-es";
import  { FormInstance, FormRules } from 'element-plus'
import "element-plus/dist/index.css";
import "dayjs/locale/zh-cn";
import "@fast-crud/fast-crud/dist/style.css";
import { useRouter, useRoute } from 'vue-router'
import { getBaseURL } from '/@/utils/baseUrl'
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

// 文件预览方法
const previewFile = (file: UploadUserFile) => {
  try {
    if (file.raw instanceof File) {
      // 未上传的文件，使用File对象
      currentPreviewFile.value = file.raw;
    } else if (file.url) {
      // 已上传成功的文件，使用返回的URL
      // 根据文件名称判断文件类型，获取对应的文件ID
      let fileId = null;
      const fileName = file.name || '';
      if (fileName.includes('身份证人像面')) {
        fileId = id_card_front.value;
      } else if (fileName.includes('身份证国徽面')) {
        fileId = id_card_back.value;
      } else if (fileName.includes('社保资料')) {
        fileId = social_security_file.value;
      } else {
        // 职业证书，从certificateFileIds中查找
        fileId = certificateFileIds.value[String(file.uid)];
      }
      currentPreviewFile.value = {
        url: file.url,
        name: file.name || '文件预览',
        id: fileId
      };
    } else {
      ElMessage.warning('无法预览此文件');
      return;
    }

    previewTitle.value = file.name || '文件预览';
    previewDialogVisible.value = true;
  } catch (error) {
    console.error('预览文件失败:', error);
    ElMessage.error('预览文件失败');
  }
};

// 关闭预览对话框
const handlePreviewClose = () => {
  currentPreviewFile.value = null;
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
const id_card_front1 = ref<UploadUserFile[]>([])
const id_card_back1 = ref<UploadUserFile[]>([])
const social_security_file1 = ref<UploadUserFile[]>([])
const dialogFormVisible = ref(false);
const certificate_file = ref('')
const baseURL = import.meta.env.VITE_API_URL;
const certificateFileIds = ref<Record<string, string | number>>({})
const originalCertificateFileIds = ref<Array<string | number>>([])
interface RuleForm {
    id?: string
    name: string
    id_number: string
    id_expiry?: string[]
    social_security?: string[]
    purpose: string
    id_expiry_start: string
    id_expiry_end: string
    social_security_start: string
    social_security_end: string
    title: string
    gender: string
    phone: string
    position: string
    is_enabled: boolean
    bidder_identity: string
    id_card_front1: UploadUserFile[],
    id_card_back1: UploadUserFile[],
    social_security_file1: UploadUserFile[],
    certificate_files: UploadUserFile[],
  }
const ruleFormRef = ref<FormInstance>()
let ruleForm = ref<RuleForm>({
    name: '',
    id_number: '', 
    purpose: '',
    title: '',
    gender: '1',
    id_expiry_start: '',
    id_expiry_end: '',
    social_security_start: '',
    social_security_end: '',
    phone: '',
    position: '',
    is_enabled: true,
    bidder_identity: '1',
    id_card_front: '',
    id_card_back: '',
    social_security_file: '',
    id_card_front1: [],
    id_card_back1: [],
    social_security_file1: [],
    certificate_files: [],
    id_expiry: [],
    social_security: []
  })
  const id_card_front = ref(null)
  const id_card_back = ref(null)
  const social_security_file = ref(null)

// 身份证人像面上传成功处理函数
const handleIdCardFrontSuccess = async function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    // 将返回的id赋值给对应的变量
    id_card_front.value = response.data.id;

    // 显示全屏loading
    const loadingInstance = ElLoading.service({
      lock: true,
      text: '正在识别身份证信息，请稍候...',
      background: 'rgba(0, 0, 0, 0.5)'
    })

    // 调用 OCR 识别接口
    try {
      const ocrRes = await ExtractIdCardInfo(response.data.id);
      if (ocrRes && ocrRes.code === 2000 && ocrRes.data) {
        const ocrData = ocrRes.data;
        // 回填表单
        if (ocrData.name) {
          ruleForm.value.name = ocrData.name;
        }
        if (ocrData.id_number) {
          ruleForm.value.id_number = ocrData.id_number;
        }
        if (ocrData.gender && ocrData.gender !== '3') {
          ruleForm.value.gender = ocrData.gender;
        }
        ElMessage({ type: 'success', message: '身份证信息识别成功，请核对信息' });
      } else {
        ElMessage({ type: 'warning', message: ocrRes?.msg || '身份证识别未返回有效数据' });
      }
    } catch (ocrError) {
      console.error('身份证 OCR 识别失败:', ocrError);
      ElMessage({ type: 'warning', message: '身份证自动识别失败，请手动填写信息' });
    } finally {
      loadingInstance.close()
    }
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
    fileList[0].status = 'ready'
  }
}

// 身份证国徽面上传成功处理函数
const handleIdCardBackSuccess = function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    // 将返回的id赋值给对应的变量
    id_card_back.value = response.data.id;
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
    fileList[0].status = 'ready'
  }
}

// 社保资料上传成功处理函数
const handleSocialSecuritySuccess = function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    // 将返回的id赋值给对应的变量
    social_security_file.value = response.data.id;
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
    fileList[0].status = 'ready'
  }
}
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
  
// 职业证书上传成功处理函数
const handleCertificateSuccess = function (response:any, file:any, fileList:any) {
  if(response.code == 2000){
    certificateFileIds.value[String(file.uid)] = response.data.id;
  }else{
    ElMessage({
      type: 'error',
      message: response.msg
    })
    fileList[0].status = 'ready'
  }
}

// 通用文件上传前的校验函数
const handleBeforeUpload = function(file: File, uploadType: string = 'image') {
  // 图片格式校验（身份证人像面、身份证国徽面）
  if (uploadType === 'image') {
    const isImage = ['image/png', 'image/jpeg', 'image/bmp'].includes(file.type);
    if (!isImage) {
      ElMessage({
        type: 'error',
        message: '请上传png、jpg或bmp格式的图片!'
      });
      return false;
    }
    
    // 图片大小限制：4MB
    const isLt4M = file.size / 1024 / 1024 < 4;
    if (!isLt4M) {
      ElMessage({
        type: 'error',
        message: '图片大小不能超过4MB!'
      });
      return false;
    }
  } 
  // 文件格式校验（社保资料、职业证书）
  else if (uploadType === 'file') {
    // 允许的文件类型：图片和PDF
    const allowedTypes = ['image/png', 'image/jpeg', 'image/bmp', 'application/pdf'];
    const fileExtension = file.name.split('.').pop()?.toLowerCase();
    const isAllowedExtension = ['png', 'jpg', 'bmp', 'pdf'].includes(fileExtension || '');
    
    // 同时检查MIME类型和文件扩展名
    if (!allowedTypes.includes(file.type) || !isAllowedExtension) {
      ElMessage({
        type: 'error',
        message: '请上传png、jpg、bmp格式的图片或pdf格式的文件!'
      });
      return false;
    }
    
    // 文件大小限制：100MB
    const isLt100M = file.size / 1024 / 1024 < 100;
    if (!isLt100M) {
      ElMessage({
        type: 'error',
        message: '文件大小不能超过100MB!'
      });
      return false;
    }
  }
  
  // 文件验证通过，可以上传
  return true;
}

// 身份证人像面文件选择后处理（参考资质证书实现）
const handleIdCardFrontChange = (file: UploadUserFile, fileList: UploadUserFile[]) => {
  // 只处理添加的文件
  if (file.status === 'ready') {
    // 调用上传前的校验
    const isValid = handleBeforeUpload(file.raw as File, 'image');
    if (!isValid) {
      // 从文件列表中移除无效文件
      ruleForm.value.id_card_front1 = fileList.filter(item => item.uid !== file.uid);
    } else {
      // 校验通过，自动触发上传（上传成功后会自动调用OCR识别）
      idCardFrontUploadRef.value!.submit()
    }
  }
}

// 处理文件变化，进行文件格式和大小校验
const handleFileChange = function(file: UploadUserFile, fileList: UploadUserFile[], uploadType: string = 'image') {
  // 当文件状态为 ready 时进行校验
  if (file.status === 'ready') {
    // 使用相同的校验逻辑
    const isValid = handleBeforeUpload(file.raw as File, uploadType);
    
    if (!isValid) {
      // 如果校验失败，从文件列表中移除该文件
      if (fileList && fileList.includes(file)) {
        fileList.splice(fileList.indexOf(file), 1);
      }
      
      // 更新表单中的文件列表
      const fieldName = Object.keys(ruleForm.value).find(key => {
        const field = ruleForm.value[key];
        return Array.isArray(field) && field.some(f => f.uid === file.uid);
      });
      
      if (fieldName) {
        ruleForm.value[fieldName] = ruleForm.value[fieldName].filter((f: UploadUserFile) => f.uid !== file.uid);
      }
    }
  }
}
// 删除文件方法
  const handleRemoveFile = (file: UploadUserFile, fileList?: UploadUserFile[], fileField?: string) => {
    // 根据传入的文件字段决定要操作的文件列表
    let targetFileList;
    switch(fileField) {
      case 'id_card_front1':
        targetFileList = ruleForm.value.id_card_front1;
       
        break;
      case 'id_card_back1':
        targetFileList = ruleForm.value.id_card_back1;
        break;
      case 'social_security_file1':
        targetFileList = ruleForm.value.social_security_file1;
        break;
      case 'certificate_files':
        targetFileList = ruleForm.value.certificate_files;
        break;
      default:
        return;
    }
    
    // 如果提供了fileList，则直接使用
    if (fileList) {
      ruleForm.value[fileField] = fileList;
    } else {
      // 如果没有提供fileList，从当前文件列表中移除指定文件
      ruleForm.value[fileField] = targetFileList.filter((f: UploadUserFile) => f.uid !== file.uid);
    }
    
    // 重置对应的文件变量
    switch(fileField) {
      case 'id_card_front1':
        idCardFrontFile = null;
        id_card_front.value = null;
        break;
      case 'id_card_back1':
        idCardBackFile = null;
        id_card_back.value = null;  
        break;
      case 'social_security_file1':
        socialSecurityFile = null;
        social_security_file.value = null;
        break;
      case 'certificate_files':
        delete certificateFileIds.value[String(file.uid)];
        break;
    }
  };
const disabled = ref(false)
const title = ref('新增人员')
const showDialog = () =>{
	dialogFormVisible.value = true;
  disabled.value = false
  title.value = '新增人员'
  ruleForm.value = {
      id: '',
      name: '',
      id_number: '',
      purpose: '',
      title: '',
      gender: '1',
      id_expiry_start: '',
      id_expiry_end: '',
      social_security_start: '',
      social_security_end: '',
      phone: '',
      position: '',
      is_enabled: true,
      bidder_identity: '1',
      id_card_front1: [],
      id_card_back1: [],
      social_security_file1: [],
      certificate_files: [],
      id_expiry: [],
      social_security: []
    }
  certificateFileIds.value = {}
  originalCertificateFileIds.value = []
	
}

const handleDetail = async (row: any, flag: boolean) => {
  // 创建row对象的深拷贝，避免直接修改原始数据
  ruleForm.value = { ...row };
  certificateFileIds.value = {}
  originalCertificateFileIds.value = []
  
  // 处理gender字段，确保它只能是预定义的值
  const validGenders = ['1', '2'];
  if (!validGenders.includes(ruleForm.value.gender)) {
    ruleForm.value.gender = '1';
  }
  
  // // 将字符串类型的布尔值转换为真正的布尔值
  ruleForm.value.is_enabled = row.is_enabled !== false;
  // ruleForm.value.bidder_identity = row.bidder_identity === 'true' || row.bidder_identity === true;
  
  // 安全地处理证书文件显示
  if (row.id_card_front) {
    ruleForm.value.id_card_front1 = [{
      name: '身份证人像面',
      url: row.id_card_front.url ? row.id_card_front.url : row.id_card_front.file_url,
      id: row.id_card_front.id
    }];
    id_card_front1.value = row.id_card_front.url ? row.id_card_front.url : row.id_card_front.file_url;
    id_card_front.value = row.id_card_front.id

  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.id_card_front1 = [];
    id_card_front1.value = '';
  }

  if (row.id_card_back) {
    ruleForm.value.id_card_back1 = [{
      name: '身份证国徽面',
      url: row.id_card_back.url ? row.id_card_back.url : row.id_card_back.file_url,
      id: row.id_card_back.id
    }];
    id_card_back1.value = row.id_card_back.url ? row.id_card_back.url : row.id_card_back.file_url
    id_card_back.value = row.id_card_back.id
  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.id_card_back1 = [];
    id_card_back1.value = '';
  }

  if (row.social_security_file) {
    ruleForm.value.social_security_file1 = [{
      name: '社保资料',
      url: row.social_security_file.url ? row.social_security_file.url : row.social_security_file.file_url,
      id: row.social_security_file.id
    }];
    social_security_file1.value = row.social_security_file.url ? row.social_security_file.url : row.social_security_file.file_url
    social_security_file.value = row.social_security_file.id
  } else {
    // 如果没有证书文件，初始化为空数组
    ruleForm.value.social_security_file1 = [];
    social_security_file1.value = '';
  }


  const certificateFiles = Array.isArray(row.certificates)
    ? row.certificates.filter((certificate: any) => certificate.file_list)
    : [];
  ruleForm.value.certificate_files = certificateFiles.map((certificate: any, index: number) => {
    const fileList = certificate.file_list;
    const uid = Number(certificate.id || index + 1);
    certificateFileIds.value[uid] = fileList.id;
    return {
      uid,
      name: certificate.name || fileList.name || `职业证书${index + 1}`,
      url: fileList.url ? fileList.url : fileList.file_url,
      status: 'success',
      mime_type: fileList.mime_type
    } as UploadUserFile;
  });
  originalCertificateFileIds.value = certificateFiles
    .map((certificate: any) => certificate.file_list?.id)
    .filter((fileId: string | number | undefined) => fileId !== undefined);

  // 设置对话框标题和禁用状态
  title.value = flag ? '人员详情' : '人员编辑';
  disabled.value = flag;
  
  // 安全地处理日期范围显示
  if (ruleForm.value.id_expiry_start && ruleForm.value.id_expiry_end) {
    ruleForm.value.id_expiry = [ruleForm.value.id_expiry_start, ruleForm.value.id_expiry_end];
  } else {
    ruleForm.value.id_expiry = [];
  }
  if (ruleForm.value.social_security_start && ruleForm.value.social_security_end) {
    ruleForm.value.social_security = [ruleForm.value.social_security_start, ruleForm.value.social_security_end];
  } else {
    ruleForm.value.social_security = [];
  }
  // 显示对话框
  dialogFormVisible.value = true;
}
const idCardFrontUploadRef = ref<UploadInstance>();
const idCardBackUploadRef = ref<UploadInstance>();
const socialSecurityUploadRef = ref<UploadInstance>();
const practiceCertificateUploadRef = ref<UploadInstance>();
 
const submitForm = async (formEl: FormInstance | undefined) => {
  if (!formEl) return
  
  try {
    // 使用Promise版本的validate
    const valid = await formEl.validate()
    
    if (valid) {
     
      
      // 安全地处理日期格式化
      if (ruleForm.value.id_expiry && Array.isArray(ruleForm.value.id_expiry) && 
          ruleForm.value.id_expiry.length >= 2 && 
          ruleForm.value.id_expiry[0] && ruleForm.value.id_expiry[1]) {
        // 直接使用YYYY-MM-DD格式的日期值，不需要额外格式化
        ruleForm.value.id_expiry_start = ruleForm.value.id_expiry[0]
        ruleForm.value.id_expiry_end = ruleForm.value.id_expiry[1]
      }
      
      // 处理社保有效期
      if (ruleForm.value.social_security && Array.isArray(ruleForm.value.social_security) && 
          ruleForm.value.social_security.length >= 2 && 
          ruleForm.value.social_security[0] && ruleForm.value.social_security[1]) {
        // 直接使用YYYY-MM-DD格式的日期值，不需要额外格式化
        ruleForm.value.social_security_start = ruleForm.value.social_security[0]
        ruleForm.value.social_security_end = ruleForm.value.social_security[1]
      }
      // 标记正在上传中
      const isUploading = ref(false);
      
      // 检查是否有需要上传的文件
      const hasFilesToUpload = (
        ruleForm.value.id_card_front1 && ruleForm.value.id_card_front1.some((f:any) => f.status === 'ready') ||
        ruleForm.value.id_card_back1 && ruleForm.value.id_card_back1.some((f:any) => f.status === 'ready') ||
        ruleForm.value.social_security_file1 && ruleForm.value.social_security_file1.some((f:any) => f.status === 'ready') ||
        ruleForm.value.certificate_files && ruleForm.value.certificate_files.some((f:any) => f.status === 'ready')
      );
      
      // 直接调用API上传文件的函数
      const uploadFileDirectly = async (file: File, fileType: string, fileUid?: string | number): Promise<void> => {
        return new Promise((resolve) => {
          const formData = new FormData();
          formData.append('file', file);
          
          const xhr = new XMLHttpRequest();
          const uploadUrl = getBaseURL() + 'api/system/file/';
          
          // 设置超时
          const timeoutId = setTimeout(() => {
            resolve();
          }, 120000); // 120秒超时
          
          xhr.open('POST', uploadUrl);
          // 设置请求头
          xhr.setRequestHeader('Authorization', 'JWT ' + Session.get('token'));
          
          // 处理成功响应
          xhr.onload = () => {
            clearTimeout(timeoutId);
            if (xhr.status === 200) {
              try {
                const response = JSON.parse(xhr.responseText);
                
                // 根据文件类型处理响应
                if (response.code === 2000) {
                  switch(fileType) {
                    case '身份证人像面':
                      id_card_front.value = response.data.id;
                      // 异步调用 OCR 识别（不阻塞主流程）
                      ExtractIdCardInfo(response.data.id).then(ocrRes => {
                        if (ocrRes && ocrRes.code === 2000 && ocrRes.data) {
                          const ocrData = ocrRes.data;
                          if (ocrData.name) ruleForm.value.name = ocrData.name;
                          if (ocrData.id_number) ruleForm.value.id_number = ocrData.id_number;
                          if (ocrData.gender && ocrData.gender !== '3') ruleForm.value.gender = ocrData.gender;
                          ElMessage({ type: 'success', message: '身份证信息识别成功，请核对信息' });
                        }
                      }).catch(err => {
                        console.error('身份证 OCR 识别失败:', err);
                      });
                      break;
                    case '身份证国徽面':
                      id_card_back.value = response.data.id;
                      break;
                    case '社保资料':
                      social_security_file.value = response.data.id;
                      break;
                    case '职业证书':
                      if (fileUid !== undefined) {
                        certificateFileIds.value[String(fileUid)] = response.data.id;
                        // 更新文件列表项：标记已上传并设置预览URL，
                        // 避免分多次上传时已上传文件被重复上传，且所有证书可直接预览
                        const certFile = ruleForm.value.certificate_files.find((f: any) => String(f.uid) === String(fileUid));
                        if (certFile) {
                          certFile.status = 'success';
                          certFile.url = response.data.file_url || response.data.url || '';
                        }
                      }
                      break;
                  }
                } else {
                  ElMessage({ type: 'error', message: `${fileType}上传失败: ${response.msg}` });
                }
              } catch (error) {
                console.error(`${fileType}解析响应失败:`, error);
                ElMessage({ type: 'error', message: `${fileType}上传响应解析失败` });
              }
            } else {
              console.error(`${fileType}上传失败，HTTP状态码:`, xhr.status);
              ElMessage({ type: 'error', message: `${fileType}上传失败，HTTP状态码: ${xhr.status}` });
            }
            resolve();
          };
          
          // 处理错误
          xhr.onerror = () => {
            clearTimeout(timeoutId);
            console.error(`${fileType}上传发生网络错误`);
            ElMessage({ type: 'error', message: `${fileType}上传发生网络错误` });
            resolve(); // 即使失败也resolve，确保流程继续
          };
          
          // 发送请求
          xhr.send(formData);
        });
      };
      
      if (hasFilesToUpload) {
        isUploading.value = true;
        
        try {
          // 创建上传任务数组
          const uploadPromises = [];
          
          // 处理身份证人像面上传
          if (ruleForm.value.id_card_front1 && ruleForm.value.id_card_front1.some((f:any) => f.status === 'ready')) {
            const file = ruleForm.value.id_card_front1.find((f:any) => f.status === 'ready')?.raw;
            if (file) {
              uploadPromises.push(uploadFileDirectly(file, '身份证人像面'));
            }
          }
          
          // 处理身份证国徽面上传
          if (ruleForm.value.id_card_back1 && ruleForm.value.id_card_back1.some((f:any) => f.status === 'ready')) {
            const file = ruleForm.value.id_card_back1.find((f:any) => f.status === 'ready')?.raw;
            if (file) {
              uploadPromises.push(uploadFileDirectly(file, '身份证国徽面'));
            }
          }
          
          // 处理社保资料上传
          if (ruleForm.value.social_security_file1 && ruleForm.value.social_security_file1.some((f:any) => f.status === 'ready')) {
            const file = ruleForm.value.social_security_file1.find((f:any) => f.status === 'ready')?.raw;
            if (file) {
              uploadPromises.push(uploadFileDirectly(file, '社保资料'));
            }
          }
          
          // 处理职业证书上传
          if (ruleForm.value.certificate_files && ruleForm.value.certificate_files.some((f:any) => f.status === 'ready')) {
            ruleForm.value.certificate_files
              .filter((f:any) => f.status === 'ready')
              .forEach((certificateFile: any) => {
                const file = certificateFile.raw;
                if (file) {
                  uploadPromises.push(uploadFileDirectly(file, '职业证书', certificateFile.uid));
                }
              });
          }
          
          // 等待所有上传任务完成
          if (uploadPromises.length > 0) {
            await Promise.all(uploadPromises);
          }
        } catch (error) {
          console.error('文件上传过程中发生错误:', error);
          ElMessage({ type: 'warning', message: '部分文件上传可能未完成，但将继续提交表单' });
        } finally {
          isUploading.value = false;
        }
      }
      
      // 确保在所有文件上传完成后再调用saveFormData
      await saveFormData();
    }
    
  } catch (error) { 
    // ElMessage({ type: 'error', message: '表单验证失败，请检查输入内容' });
  }
}
// 保存表单数据的函数
const saveFormData = async () => {
  // 统一使用Rename方法提交表单数据
   const saveData = {
      ...ruleForm.value,
      library:route.query.id,
      id_card_front: id_card_front.value,
      id_card_back: id_card_back.value,
      social_security_file: social_security_file.value,
      certificates: ruleForm.value.certificate_files
        .map((file: any, index: number) => ({
          file_list: certificateFileIds.value[String(file.uid)],
          name: file.name || `职业证书${index + 1}`,
          certificate_type: '职业证书',
          sort: index,
          is_enabled: true
        }))
        .filter((certificate: any) => certificate.file_list)
    };
  let res:any = {}
  if(ruleForm.value.id){
   
    res = await Rename(saveData,ruleForm.value.id)
    if(id_card_front.value !== ruleForm.value.id_card_front.id) DelFile(ruleForm.value.id_card_front.id)
    if(id_card_back.value !== ruleForm.value.id_card_back.id) DelFile(ruleForm.value.id_card_back.id)
    if(social_security_file.value !== ruleForm.value.social_security_file.id) DelFile(ruleForm.value.social_security_file.id)
    const retainedCertificateFileIds = new Set(saveData.certificates.map((certificate: any) => certificate.file_list))
    originalCertificateFileIds.value
      .filter((fileId) => !retainedCertificateFileIds.has(fileId))
      .forEach((fileId) => DelFile(fileId))
  
  } else {
    res = await AddObj(saveData, route.query.id)

  }
    if (res && res.code === 2000) {
      ElMessage({ type: 'success', message: '更新成功' })
      dialogFormVisible.value = false
      crudExpose.doRefresh()
      if (ruleFormRef.value) {
        ruleFormRef.value.resetFields();
      }
    } else {
      ElMessage({ type: 'error', message: (res && res.msg) || '更新失败' })
    }
}
const handleDrawerOpen = (row: any) => {
	roleId.value = row.id;
	roleName.value = row.name;
	drawerVisible.value = true;
};

// 取消按钮处理函数 - 关闭弹框并重置表单
const handleCancel = () => {
  // 先重置表单状态，清除验证错误
  if (ruleFormRef.value) {
    try {
      // 重置表单字段，清除验证错误提示
      ruleFormRef.value.resetFields();
    } catch (error) {
      console.warn('重置表单失败，手动重置表单数据:', error);
      // 手动重置表单数据和验证状态
      ruleForm.value = {
        name: '',
        id_number: '', 
        purpose: '',
        title: '',
        gender: '1',
        id_expiry_start: '',
        id_expiry_end: '',
        social_security_start: '',
        social_security_end: '',
        phone: '',
        position: '',
        is_enabled: true,
        bidder_identity: false,
        id_card_front1: [],
        id_card_back1: [],
        social_security_file1: [],
        certificate_files: [],
        id_expiry: [],
        social_security: []
      };
      // 重置文件相关的ref值
      id_card_front.value = null;
      id_card_back.value = null;
      social_security_file.value = null;
      // 清除文件上传列表，避免残留的文件预览
      id_card_front1.value = [];
      id_card_back1.value = [];
      social_security_file1.value = [];
      certificateFileIds.value = {};
      originalCertificateFileIds.value = [];
    }
  }
  
  // 重置crud表格数据
  // if (crudExpose && typeof crudExpose.doRefresh === 'function') {
  //   crudExpose.doRefresh();
  // }
  
  // 最后关闭弹框
  dialogFormVisible.value = false;
};

const rules = reactive<FormRules<RuleForm>>({
  name: [
    { required: true, message: '请输入姓名', trigger: 'blur' },
    { min: 1, max: 20, message: '', trigger: 'blur' },
  ],
  id_number: [
    { required: true, message: '请输入身份证号', trigger: 'blur' },
    { min: 18, max: 18, message: '身份证号必须为18位', trigger: 'blur' },
    { 
      pattern: /^[1-9]\d{5}(18|19|20)\d{2}((0[1-9])|(1[0-2]))(([0-2][1-9])|10|20|30|31)\d{3}[0-9Xx]$/,
      message: '请输入有效的18位身份证号',
      trigger: 'blur'
    },
  ],
  title: [
    { required: false, message: '请输入职称', trigger: 'blur' },
    // { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  phone: [
    { required: false, message: '请输入联系方式', trigger: 'blur' },
    { pattern: /^1[3-9]\d{9}$/, message: '请输入有效的手机号码', trigger: 'blur' },
  ],
  position: [
    { required: false, message: '请输入职务', trigger: 'blur' },
    // { min: 1, max: 99, message: '', trigger: 'blur' },
  ],
  bidder_identity: [
    { required: false, message: '请选择是否为属性', trigger: 'blur' },
  ],
  is_enabled: [
    { required: true, message: '请选择是否可用', trigger: 'blur' },
  ],
  id_expiry: [
    { required: true, message: '请选择身份证有效期', trigger: 'blur' },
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
  social_security: [
    { required: true, message: '请选择社保有效期', trigger: 'blur' },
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
  id_card_front1:[
     { required: true, message: '请上传身份证正面', trigger: 'blur' },

  ],
  id_card_back1:[
     { required: true, message: '请上传身份证反面', trigger: 'blur' },

  ], 
  social_security_file1:[
     { required: true, message: '请上传社保证明', trigger: 'blur' },

  ], 
  certificate_files:[
     { required: true, message: '请上传执业资格证书', trigger: 'blur' },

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
