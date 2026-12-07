<template>
  <el-dialog
    v-model="dialogVisible"
    :title="props.title"
    width="400px"
    :close-on-click-modal="true"
    :close-on-press-escape="false"
  >
    <div class="form-container">
      <el-form ref="formRef" :model="formData" :validate-on-rule-change="false">
        <el-form-item prop="name" :rules="[{ required: true, message: '请输入称呼', trigger: [] }]">
          <div class="form-label">您的称呼</div>
          <div class="input-with-radio">
            <el-input v-model="formData.name" placeholder="请输入您的称呼" />
            <div class="radio-wrapper">
              <el-radio-group v-model="formData.gender" size="small">
                <el-radio-button label="男士" />
                <el-radio-button label="女士" />
              </el-radio-group>
            </div>
          </div>
        </el-form-item>
        
        <el-form-item prop="phone" :rules="[
          { required: true, message: '请输入手机号码', trigger: [] },
          { pattern: /^1[3-9]\d{9}$/, message: '请输入正确的手机号码', trigger: [] }
        ]">
          <div class="form-label">手机号码</div>
          <div class="standard-input">
            <el-input v-model="formData.phone" placeholder="请输入手机号码" type="tel" />
          </div>
        </el-form-item>
        
        <el-form-item prop="company" :rules="[{ required: true, message: '请输入公司名称', trigger: [] }]">
          <div class="form-label">公司名称</div>
          <div class="standard-input">
            <el-input v-model="formData.company" placeholder="请输入公司名称" />
          </div>
        </el-form-item>
      </el-form>
    </div>
    <template #footer>
      <span class="dialog-footer">
        <el-button type="primary" @click="handleConfirm">确认</el-button>
      </span>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, watch } from 'vue';
import { ElMessage } from 'element-plus';

// 定义组件的props
const props = defineProps({
  visible: {
    type: Boolean,
    required: true
  },
  title: {
    type: String,
    default: '预约演示'
  }
});
const emit = defineEmits(['update:visible', 'confirm']);

// 创建一个响应式引用，用于在组件内部控制对话框的显示/隐藏
const dialogVisible = ref(props.visible);

// 监听props中的visible变化，同步到组件内部的dialogVisible
watch(() => props.visible, (newValue) => {
  dialogVisible.value = newValue;
});

// 监听组件内部的dialogVisible变化，同步回父组件
watch(dialogVisible, (newValue) => {
  emit('update:visible', newValue);
  
  // 当弹窗关闭时，清空表单数据并重置表单验证状态
  if (!newValue && formRef.value) {
    formData.name = '';
    formData.gender = '';
    formData.phone = '';
    formData.company = '';
    
    // 重置表单验证
    formRef.value.resetFields();
  }
});

// 表单数据
const formData = reactive({
  name: '',
  gender: '',
  phone: '',
  company: ''
});

const formRef = ref();

// 处理确认按钮点击事件
const handleConfirm = async () => {
  try {
    // 验证表单
    await formRef.value.validate();
    
    // 提交数据到父组件
    emit('confirm', { ...formData });
    
    // 重置表单
    formData.name = '';
    formData.gender = '';
    formData.phone = '';
    formData.company = '';
    
    // 关闭对话框
    dialogVisible.value = false;
    
    // 显示成功提示
    ElMessage({ message: '预约成功，我们会尽快与您联系！', type: 'success' });
  } catch (error) {
    // 表单验证失败
    // console.log('表单验证失败', error);
  }
};
</script>

<style scoped>
.form-container {
  padding: 10px 0;
}

.form-label {
  font-size: 14px;
  color: #333;
  margin-bottom: 8px;
  font-weight: 500;
}

.dialog-footer {
  display: flex;
  justify-content: center;
  gap: 10px;
}

/* 标准输入框容器 - 确保所有输入框宽度一致 */
.standard-input {
  width: 100%;
}

/* 带单选按钮的输入框容器 */
.input-with-radio {
  position: relative;
  width: 100%;
}

/* 输入框样式 */
.input-with-radio .el-input,
.standard-input .el-input {
  width: 100%;
}

/* 单选按钮包装器 */
.radio-wrapper {
  position: absolute;
  right: 1px;
  top: 1px;
  bottom: 1px;
  display: flex;
  align-items: center;
  padding: 0 8px;
}

/* 调整单选按钮样式 */
.radio-wrapper .el-radio-group {
  display: flex;
  align-items: center;
}

.radio-wrapper .el-radio-button {
  margin: 0;
}

.radio-wrapper .el-radio-button__inner {
  border: none;
  padding: 0 6px;
  font-size: 11px;
  height: 24px;
  line-height: 24px;
  background: transparent;
}

/* 确保选中状态样式正确 */
.radio-wrapper .el-radio-button.is-active .el-radio-button__inner {
  background: #409eff;
  color: #fff;
}
</style>

<style scoped>
.form-container {
  padding: 0 20px;
}

.form-label {
  font-size: 14px;
  font-weight: 500;
  color: #303133;
  margin-bottom: 8px;
}

.name-input-wrapper {
  width: 100%;
}

.combined-input {
  position: relative;
  width: 100%;
}

.combined-input .el-input {
  width: 100%;
  padding-right: 120px;
}

.radio-inside {
  position: absolute;
  right: 0;
  top: 0;
  height: 100%;
  display: flex;
  align-items: center;
  background: #fff;
  border-left: 1px solid #dcdfe6;
  padding: 0 10px;
}

.radio-inside .el-radio-button__inner {
  border: none;
  padding: 0 10px;
  font-size: 12px;
  height: 32px;
  line-height: 32px;
}

.radio-inside .el-radio-button {
  margin: 0;
}

.dialog-footer {
  display: flex;
  justify-content: center;
  width: 100%;
}
</style>