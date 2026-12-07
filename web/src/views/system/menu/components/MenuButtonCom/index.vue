<template>
	<fs-crud ref="crudRef"  v-bind="crudBinding"> 
		<template #cell-rowHandle-right="scope">
          <el-button class="row-handle-btn" type="danger" link size="small" :title="scope.row.id"
                        @click="del(scope.row)"  style="font-size: 14px;padding: 0px;" v-auth="'menu:Delete'">删除</el-button>
        </template>
	</fs-crud>
</template>

<script lang="ts" setup>
import { ref } from 'vue';
import { useFs } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import { MenuTreeItemType } from '../../types';
import * as api from './api';
import { ElMessage, ElMessageBox } from 'element-plus';
// 当前选择的菜单信息
let selectOptions: any = ref({ name: null });
const del = (row: any) => {
	ElMessageBox.confirm('确定删除该按钮吗？', '提示', {
		confirmButtonText: '确定',
		cancelButtonText: '取消',
		type: 'warning',
	}).then(() => {
		api.DelObj(row.id).then((res: any) => {
			if (res.code === 2000) {
				crudExpose.doRefresh();
				ElMessage.success('删除成功');
			} else {
				ElMessage.error(res.msg || '删除失败');
			}
		});
	});
};
const { crudRef, crudBinding, crudExpose, context } = useFs({ createCrudOptions, context: { selectOptions } });
const { doRefresh, setTableData } = crudExpose;

const handleRefreshTable = (record: MenuTreeItemType) => {
	if (!record.is_catalog && record.id) {
		selectOptions.value = record;
		doRefresh();
	} else {
		//清空表格数据
		setTableData([]);
	}
};

defineExpose({ selectOptions, handleRefreshTable });
</script>
