<template>
    <el-dialog
        v-model="dialogVisible"
        title="提取商务标模板"
        width="1100px"
        :close-on-click-modal="false"
        @closed="resetAll"
    >
        <!-- 步骤1：上传 -->
        <div v-if="step === 1" class="extract-upload">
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
                <div class="upload-dragger">
                    <el-icon style="color: #409eff; font-size: 40px;"><UploadFilled /></el-icon>
                    <div class="el-upload__text" style="color: #409eff;">
                        点击上传或拖拽历史商务标文件到此处
                    </div>
                    <div class="el-upload__tip">
                        上传历史写过的商务标（docx/pdf/txt），系统自动识别其中可复用的模板章节
                    </div>
                </div>
            </el-upload>
        </div>

        <!-- 步骤2：扫描中 -->
        <div v-else-if="step === 2" class="extract-loading">
            <el-icon class="is-loading" :size="40" color="#409eff"><Loading /></el-icon>
            <p>正在扫描标书章节，识别可复用模板，请稍候...</p>
        </div>

        <!-- 步骤3：候选清单 -->
        <div v-else-if="step === 3" class="extract-step">
            <el-alert
                type="info"
                :closable="false"
                show-icon
                title="已识别出以下章节，勾选需要提取为模板的章节后点击「开始提取」"
                style="margin-bottom: 12px;"
            />
            <el-table
                ref="candidateTableRef"
                :data="candidates"
                max-height="420"
                @selection-change="handleSelectionChange"
            >
                <el-table-column type="selection" width="45" />
                <el-table-column prop="title" label="章节标题" min-width="220" show-overflow-tooltip />
                <el-table-column prop="suggested_name" label="建议模板名" min-width="160" />
                <el-table-column label="通用性" width="90">
                    <template #default="{ row }">
                        <el-tag :type="row.is_template ? 'success' : 'info'" size="small">
                            {{ row.is_template ? '是' : '否' }}
                        </el-tag>
                    </template>
                </el-table-column>
                <el-table-column prop="reason" label="判断理由" min-width="220" show-overflow-tooltip />
            </el-table>
        </div>

        <!-- 步骤4：提取中 -->
        <div v-else-if="step === 4" class="extract-loading">
            <el-icon class="is-loading" :size="40" color="#409eff"><Loading /></el-icon>
            <p>正在提取模板并查重，请稍候...</p>
        </div>

        <!-- 步骤5：确认保存 -->
        <div v-else-if="step === 5" class="extract-step">
            <div v-if="results.length === 0" class="no-result">
                未提取到任何模板
            </div>
            <div
                v-for="(item, i) in results"
                :key="i"
                class="result-card"
                :class="{ 'is-conflict': item.conflict && item.conflict.exists }"
            >
                <div class="result-card-header">
                    <el-tag
                        size="small"
                        :type="item.conflict && item.conflict.exists ? 'warning' : 'success'"
                    >
                        {{ item.conflict && item.conflict.exists ? '与已有模板重复' : '新模板' }}
                    </el-tag>
                    <span class="result-title">{{ item.name || '未命名模板' }}</span>
                </div>
                <el-form label-width="80px" class="result-form">
                    <el-form-item label="模板名称">
                        <el-input v-model="item.name" placeholder="模板名称" />
                    </el-form-item>
                    <el-form-item label="模板描述">
                        <el-input v-model="item.description" type="textarea" :rows="2" placeholder="用途与适用场景" />
                    </el-form-item>
                    <el-form-item label="模板内容">
                        <!-- P3 后提取直出 HTML，编辑器与模板库统一用 tiptap -->
                        <TiptapField v-model="item.content" />
                    </el-form-item>
                </el-form>
                <div v-if="item.conflict && item.conflict.exists" class="conflict-box">
                    <el-radio-group v-model="item.action">
                        <el-radio label="keep_old">保留旧的（不保存）</el-radio>
                        <el-radio label="use_new">用新的（替换入库）</el-radio>
                        <el-radio label="skip">跳过</el-radio>
                    </el-radio-group>
                    <div class="conflict-tip">库中已有：「{{ item.conflict.existing_template_name }}」</div>
                </div>
                <div v-else class="conflict-box">
                    <el-checkbox v-model="item.keepThis">保存此模板</el-checkbox>
                </div>
            </div>
            <el-alert
                v-if="errors.length"
                type="warning"
                :closable="false"
                show-icon
                :title="`以下章节提取失败（已跳过，可重新提取）：${errors.map(e => '#' + e.index).join('、')}`"
                style="margin-top: 12px;"
            />
        </div>

        <template #footer>
            <div v-if="step === 1">
                <el-button @click="dialogVisible = false">取消</el-button>
            </div>
            <div v-else-if="step === 3">
                <el-button @click="handleReUpload">重新上传</el-button>
                <el-button
                    type="primary"
                    :loading="extracting"
                    :disabled="selectedIndexes.length === 0"
                    @click="handleExtract"
                >
                    开始提取（{{ selectedIndexes.length }}）
                </el-button>
            </div>
            <div v-else-if="step === 5">
                <el-button @click="handleBackToSelect">返回重选</el-button>
                <el-button type="primary" :loading="saving" @click="handleSave">确认保存</el-button>
            </div>
        </template>
    </el-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { Loading, UploadFilled } from '@element-plus/icons-vue';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { ExtractTemplates, SaveExtracted, ScanTemplates } from './api';
import TiptapField from './TiptapField.vue';

const props = defineProps<{ modelValue: boolean; libraryId: string | number }>();
const emit = defineEmits(['update:modelValue', 'saved']);

const dialogVisible = computed({
    get: () => props.modelValue,
    set: (v) => emit('update:modelValue', v),
});

const step = ref(1);
const fileList = ref<any[]>([]);
const uploadRef = ref();
const fileId = ref('');
const candidates = ref<any[]>([]);
const selectedIndexes = ref<number[]>([]);
const candidateTableRef = ref();
const extracting = ref(false);
const results = ref<any[]>([]);
const errors = ref<any[]>([]);
const saving = ref(false);

const uploadHeaders = computed(() => ({ Authorization: 'JWT ' + Session.get('token') }));
const uploadUrl = getBaseURL() + 'api/system/file/';

const handleBeforeUpload = (file: File) => {
    const allowedTypes = ['.doc', '.docx', '.pdf', '.txt'];
    const ext = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
    if (!allowedTypes.includes(ext)) {
        ElMessage.error('文件类型不支持，请上传 DOC、DOCX、PDF 或 TXT 格式的文件');
        return false;
    }
    if (file.size > 200 * 1024 * 1024) {
        ElMessage.error('上传文件超出限制，单个文件不超过 200MB');
        return false;
    }
    return true;
};

const handleUploadSuccess = async (response: any) => {
    if (response.code !== 2000) {
        ElMessage.error(response.msg || '上传失败');
        return;
    }
    fileId.value = response.data.id;
    step.value = 2;
    await scan();
};

const scan = async () => {
    try {
        const res = await ScanTemplates(fileId.value);
        if (!dialogVisible.value) return;
        if (res.code === 2000 && Array.isArray(res.data) && res.data.length > 0) {
            candidates.value = res.data;
            step.value = 3;
            await nextTick();
            if (!dialogVisible.value) return;
            toggleDefaultSelection();
        } else {
            ElMessage.warning('未识别到可复用模板，或扫描失败');
            step.value = 1;
        }
    } catch (e) {
        if (!dialogVisible.value) return;
        ElMessage.warning('扫描失败，请重试');
        step.value = 1;
    }
};

const toggleDefaultSelection = () => {
    candidates.value.forEach((row) => {
        if (row.is_template) {
            candidateTableRef.value?.toggleRowSelection(row, true);
        }
    });
};

const handleSelectionChange = (rows: any[]) => {
    selectedIndexes.value = rows.map((r) => r.index);
};

// 重新上传：清空 el-upload 已选文件（否则 :limit="1" 会卡住），并重置所有状态
const handleReUpload = () => {
    uploadRef.value?.clearFiles();
    resetAll();
};

// 返回重选：el-table 重新挂载后恢复用户之前的勾选
const handleBackToSelect = async () => {
    step.value = 3;
    await nextTick();
    if (!dialogVisible.value) return;
    restoreSelection();
};

const restoreSelection = () => {
    candidates.value.forEach((row) => {
        if (selectedIndexes.value.includes(row.index)) {
            candidateTableRef.value?.toggleRowSelection(row, true);
        }
    });
};

const handleExtract = async () => {
    if (selectedIndexes.value.length === 0) {
        ElMessage.warning('请至少勾选一个章节');
        return;
    }
    extracting.value = true;
    step.value = 4;
    try {
        const res = await ExtractTemplates(fileId.value, selectedIndexes.value, props.libraryId);
        if (!dialogVisible.value) return;
        if (res.code === 2000) {
            results.value = (res.data?.results || []).map((r: any) => ({
                ...r,
                action: r.conflict && r.conflict.exists ? 'keep_old' : 'use_new',
                keepThis: true,
            }));
            errors.value = res.data?.errors || [];
            step.value = 5;
        } else {
            ElMessage.error(res.msg || '提取失败');
            step.value = 3;
        }
    } catch (e) {
        if (!dialogVisible.value) return;
        ElMessage.error('提取失败');
        step.value = 3;
    } finally {
        extracting.value = false;
    }
};

const handleSave = async () => {
    saving.value = true;
    try {
        const items = results.value.map((r) => {
            const action = r.conflict && r.conflict.exists ? r.action : r.keepThis ? 'use_new' : 'skip';
            return {
                name: r.name,
                description: r.description,
                content: r.content,
                action,
                existing_template_id: r.conflict && r.conflict.exists ? r.conflict.existing_template_id : null,
            };
        });
        const res = await SaveExtracted(fileId.value, props.libraryId, items);
        if (res.code === 2000) {
            ElMessage.success(`已保存 ${res.data?.created ?? 0} 个模板`);
            dialogVisible.value = false;
            emit('saved');
        } else {
            ElMessage.error(res.msg || '保存失败');
        }
    } catch (e) {
        ElMessage.error('保存失败');
    } finally {
        saving.value = false;
    }
};

const resetAll = () => {
    step.value = 1;
    fileList.value = [];
    fileId.value = '';
    candidates.value = [];
    selectedIndexes.value = [];
    results.value = [];
    errors.value = [];
    extracting.value = false;
    saving.value = false;
};
</script>

<style scoped lang="scss">
.extract-upload {
    padding: 20px 0;
    :deep(.el-upload) { width: 100%; }
    .upload-dragger {
        padding: 30px 20px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
    }
}
.extract-loading {
    padding: 60px 0;
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 16px;
    color: #606266;
    font-size: 14px;
}
.extract-step { padding: 8px 0; }
.no-result {
    text-align: center;
    color: #909399;
    padding: 30px 0;
}
.result-card {
    border: 1px solid #e4e7ed;
    border-radius: 6px;
    padding: 12px;
    margin-bottom: 16px;
    &.is-conflict { border-color: #e6a23c; }
    .result-card-header {
        display: flex;
        align-items: center;
        margin-bottom: 8px;
        .result-title { font-weight: 600; margin-left: 8px; }
    }
    .result-form { margin-top: 4px; }
    .conflict-box {
        margin-top: 8px;
        padding: 8px 12px;
        background: #fdf6ec;
        border-radius: 4px;
        .conflict-tip { color: #e6a23c; font-size: 12px; margin-top: 4px; }
    }
}
</style>
