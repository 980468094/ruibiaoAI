<template>
  <fs-page>
    <fs-crud ref="crudRef" v-bind="crudBinding">
      <template #cell-rowHandle-right="scope">
        <el-button v-auth="'documentSet:Delete'" type="danger" link size="mini" @click="handleDelete(scope)">删除</el-button>
      </template>
    </fs-crud>
  </fs-page>
</template>

<script lang="ts" setup>
import { ref, onMounted, watch } from 'vue';
import { useExpose, useCrud } from '@fast-crud/fast-crud';
import { storeToRefs } from 'pinia';
import { createCrudOptions } from './crud';
import { ElMessageBox,ElMessage } from 'element-plus'
import { DelObj } from './api';
import { Session } from '/@/utils/storage';
import { useUserInfo } from '/@/stores/userInfo';
// crud组件的ref
const crudRef = ref();
// crud 配置的ref
const crudBinding = ref();
// 暴露的方法
const { crudExpose } = useExpose({ crudRef, crudBinding });
// 你的crud配置
const { crudOptions } = createCrudOptions({ crudExpose });
// 初始化crud配置
const { resetCrudOptions } = useCrud({ crudExpose, crudOptions });
// 删除记录
const handleDelete = async function (context: any) {
   ElMessageBox.confirm(
    '您确定要删除该记录吗？',
    '删除确认',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning'
    }
  ).then(async () => {
    try {
      const res = await DelObj(context.row.id);
      if (res.code == 2000) {
        // 删除成功后，重新从后端获取数据
        crudExpose.doRefresh();
        ElMessage({
          type: 'success',
          message: '删除成功'
        });
      }
    } catch (error) {
      ElMessage({
        type: 'error',
        message: '删除失败，请重试'
      });
    }
  }).catch(() => {
    // 用户取消删除
  });

}
// 页面打开后获取列表数据
const { userInfos } = storeToRefs(useUserInfo());
onMounted(() => {
  // 未登录产品主页：不自动拉取列表（避免 401 自动弹登录），用户可自由浏览
  if (Session.get('token')) {
    crudExpose.doRefresh();
  } else if (crudExpose.crudBinding.value?.pagination) {
    // 匿名空列表：分页总数初始化为 0，避免 fast-crud 默认 total 与空表格不一致（「共 1 条」）
    crudExpose.crudBinding.value.pagination.total = 0;
  }
});
// 弹窗登录成功后本页组件被复用不会重新挂载，监听登录态变化主动刷新列表
watch(
  () => userInfos.value.username,
  (val) => {
    if (val) crudExpose.doRefresh();
  }
);
</script>
