<template>
    <fs-page class="business-template-page">
        <fs-crud ref="crudRef" v-bind="crudBinding">
            <!-- 自定义新增按钮区域 -->
            <template #actionbar-right>
                <el-button type="success" @click="extractDialogVisible = true">
                    <el-icon><UploadFilled /></el-icon>
                    提取模板
                </el-button>
                <el-button type="primary" @click="showAddDialog">
                    <el-icon><Plus /></el-icon>
                    新增模板
                </el-button>
            </template>
        </fs-crud>

        <!-- 新增模板对话框 -->
        <el-dialog
            v-model="addDialogVisible"
            class="credit-edit-dialog"
            title="新增商务模板"
            width="760"
            :close-on-click-modal="false"
            @closed="resetAddForm"
        >
            <p class="credit-subtitle">上传模板文件，自动解析出模板名称与描述，确认后保存</p>

            <!-- 步骤指示 -->
            <div class="credit-steps">
                <span class="credit-step" data-step="1" :class="{ 'is-active': addStep === 1, 'is-done': addStep > 1 }">上传文件</span>
                <span class="credit-step" data-step="2" :class="{ 'is-active': addStep === 2, 'is-done': addStep > 2 }">解析模板</span>
                <span class="credit-step" data-step="3" :class="{ 'is-active': addStep === 3 }">确认信息</span>
            </div>

            <!-- 步骤1：上传文件 -->
            <div v-if="addStep === 1" class="upload-section credit-upload">
                <el-upload
                    ref="uploadRef"
                    v-model:file-list="fileList"
                    accept=".doc,.docx,.pdf,.txt"
                    :headers="uploadHeaders"
                    :action="uploadUrl"
                    :on-success="handleUploadSuccess"
                    :before-upload="handleBeforeUpload"
                    :limit="1"
                    drag
                >
                    <div class="credit-drop">
                        <el-icon class="credit-drop__icon"><UploadFilled /></el-icon>
                        <div class="credit-drop__title">上传模板文件</div>
                        <div class="credit-drop__hint">支持 DOC、DOCX、PDF、TXT 格式，单个文件不超过 200MB</div>
                    </div>
                </el-upload>
            </div>

            <!-- 步骤2：解析中 -->
            <div v-else-if="addStep === 2" class="parsing-section">
                <div class="parsing-content">
                    <el-icon class="parsing-icon is-loading" :size="40"><Loading /></el-icon>
                    <p class="parsing-text">正在解析模板文件，请稍候...</p>
                </div>
            </div>

            <!-- 步骤3：确认信息 -->
            <div v-else-if="addStep === 3" class="confirm-section">
                <el-form
                    ref="addFormRef"
                    class="credit-edit-form"
                    :model="addForm"
                    :rules="addFormRules"
                    label-position="top"
                >
                    <el-form-item label="模板文件">
                        <div class="file-info">
                            <el-icon :size="20"><Document /></el-icon>
                            <span class="file-info__name">{{ uploadedFileName }}</span>
                        </div>
                    </el-form-item>
                    <div class="credit-grid">
                        <el-form-item class="is-wide" label="模板名称" prop="name">
                            <el-input
                                v-model="addForm.name"
                                placeholder="请输入模板名称"
                                clearable
                            />
                        </el-form-item>
                        <el-form-item class="is-wide" label="模板描述" prop="description">
                            <el-input
                                v-model="addForm.description"
                                type="textarea"
                                :rows="3"
                                placeholder="请输入模板描述"
                            />
                        </el-form-item>
                    </div>
                </el-form>
            </div>

            <!-- 对话框底部按钮 -->
            <template #footer>
                <div v-if="addStep === 1" class="credit-actions">
                    <el-button @click="addDialogVisible = false">取消</el-button>
                </div>
                <div v-else-if="addStep === 2">
                    <!-- 解析中不显示按钮 -->
                </div>
                <div v-else-if="addStep === 3" class="credit-actions">
                    <el-button @click="addStep = 1">重新上传</el-button>
                    <el-button v-if="parseFailed && uploadedFileId" @click="parseTemplateFile(uploadedFileId)">重新解析</el-button>
                    <el-button type="primary" :loading="saving" @click="handleSave">
                        确定保存
                    </el-button>
                </div>
            </template>
        </el-dialog>

        <!-- 提取模板弹窗 -->
        <ExtractDialog
            v-model="extractDialogVisible"
            :library-id="libraryId"
            @saved="crudExpose.doRefresh()"
        />
    </fs-page>
</template>

<script lang="ts" setup>
import { ref, reactive, onMounted, computed } from 'vue';
import { useRouter } from 'vue-router';
import { useFs } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import { AddObj, ParseTemplate } from './api';
import ExtractDialog from './ExtractDialog.vue';
import { ElMessage } from 'element-plus';
import { Plus, UploadFilled, Loading, Document } from '@element-plus/icons-vue';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';

const router = useRouter();
const libraryId = router.currentRoute.value.query.id as string;

// FastCRUD 初始化，列表查询时自动带 library 参数
const { crudBinding, crudRef, crudExpose } = useFs({
    createCrudOptions: (opts: any) => {
        const result = createCrudOptions(opts);
        // 拦截 pageRequest 自动注入 library 参数
        const originalPageRequest = result.crudOptions.request!.pageRequest;
        result.crudOptions.request!.pageRequest = async (query: any) => {
            query.library = libraryId;
            return await originalPageRequest(query);
        };
        return result;
    },
});

// 提取模板弹窗
const extractDialogVisible = ref(false);

// 新增对话框相关状态
const addDialogVisible = ref(false);
const addStep = ref(1);
const saving = ref(false);
// 解析会话令牌:关弹窗/重新发起解析后,旧请求的迟到响应不得再改 UI 状态
const parseSession = ref(0);
// 最近一次解析是否失败(超时/异常/后端报错),失败时第 3 步提供"重新解析"
const parseFailed = ref(false);
const fileList = ref<any[]>([]);
const uploadedFileId = ref<string>('');
const uploadedFileName = ref<string>('');
const uploadRef = ref();
const addFormRef = ref();

const uploadHeaders = computed(() => ({
    Authorization: 'JWT ' + Session.get('token'),
}));
const uploadUrl = getBaseURL() + 'api/system/file/';

const addForm = reactive({
    name: '',
    description: '',
    content: '',
    file: null as number | null,
});

const addFormRules = {
    name: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
};

const showAddDialog = () => {
    addStep.value = 1;
    addDialogVisible.value = true;
};

const handleBeforeUpload = (file: File) => {
    const allowedTypes = ['.doc', '.docx', '.pdf', '.txt'];
    const ext = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
    if (!allowedTypes.includes(ext)) {
        ElMessage.error('文件类型不支持，请上传 DOC、DOCX、PDF 或 TXT 格式的文件');
        return false;
    }
    const maxSize = 200 * 1024 * 1024;
    if (file.size > maxSize) {
        ElMessage.error('上传文件超出限制，单个文件不超过 200MB');
        return false;
    }
    return true;
};

const handleUploadSuccess = (response: any) => {
    if (response.code !== 2000) {
        ElMessage.error(response.msg || '上传失败');
        return;
    }
    uploadedFileId.value = response.data.id;
    uploadedFileName.value = response.data.name || '未知文件';
    addForm.file = response.data.id;
    addStep.value = 2;
    parseTemplateFile(response.data.id);
};

const parseTemplateFile = async (fileId: string) => {
    const session = ++parseSession.value;
    parseFailed.value = false;
    addStep.value = 2;
    try {
        const res = await ParseTemplate(fileId);
        if (res.code === 2000 && res.data) {
            addForm.name = res.data.name || '';
            addForm.description = res.data.description || '';
            addForm.content = res.data.content || '';
        } else {
            parseFailed.value = true;
            ElMessage.warning(res.msg || '解析失败，请手动填写');
        }
    } catch (error: any) {
        parseFailed.value = true;
        const isTimeout = /timeout|超时/i.test(String(error?.message || ''));
        ElMessage.warning(isTimeout ? '解析请求超时，可点"重新解析"重试，或手动填写' : '解析失败，请手动填写');
    } finally {
        if (session === parseSession.value) {
            addStep.value = 3;
        }
    }
};

const handleSave = async () => {
    if (!addFormRef.value) return;
    try {
        await addFormRef.value.validate();
    } catch {
        return;
    }

    saving.value = true;
    try {
        const res = await AddObj({
            name: addForm.name,
            description: addForm.description,
            content: addForm.content,
            file: addForm.file,
            library: libraryId,
        });
        if (res.code === 2000) {
            ElMessage.success('模板创建成功');
            addDialogVisible.value = false;
            crudExpose.doRefresh();
        } else {
            ElMessage.error(res.msg || '创建失败');
        }
    } catch (error: any) {
        ElMessage.error(error?.message || '创建失败');
    } finally {
        saving.value = false;
    }
};

const resetAddForm = () => {
    parseSession.value++;
    parseFailed.value = false;
    addStep.value = 1;
    addForm.name = '';
    addForm.description = '';
    addForm.content = '';
    addForm.file = null;
    fileList.value = [];
    uploadedFileId.value = '';
    uploadedFileName.value = '';
};

onMounted(() => {
    crudExpose.doRefresh();
});
</script>

<style scoped lang="scss">
/* el-dialog 默认 appendToBody=false（teleport 关闭），弹窗就地渲染在 .business-template-page 子树内 */
.business-template-page {
    /* 步骤1 上传区：内边距 / 拖拽区边框由全局 .credit-upload + .credit-drop 接管 */

    .parsing-section {
        padding: 60px 0;
        text-align: center;

        .parsing-content {
            display: flex;
            flex-direction: column;
            align-items: center;
        }

        .parsing-icon {
            color: var(--el-color-primary, #409eff);
        }

        .parsing-text {
            margin: 16px 0 0;
            color: #606266;
            font-size: 14px;
        }
    }

    .confirm-section {
        padding: 20px 0;

        .file-info {
            display: flex;
            align-items: center;
            gap: 8px;
            color: #606266;
        }
    }
}
</style>
