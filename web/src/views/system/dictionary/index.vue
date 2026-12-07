<template>
	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding"> 
			<template #cell-rowHandle-right="scope">
				<el-button @click="del(scope.row, scope.row.id)" class="row-handle-btn" type="danger" link v-auth="'dictionary:Delete'">删除</el-button>
			</template>
		</fs-crud>
		<subDict ref="subDictRef"></subDict>
	</fs-page>
</template>

<script lang="ts" setup name="dictionary">
import { ref, onMounted, defineAsyncComponent } from 'vue';
import { useFs } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import { DelObj } from './api';
import { ElMessage } from 'element-plus';
import { confirmDelete } from '/@/utils/confirmDelete';

const subDict = defineAsyncComponent(() => import('./subDict/index.vue'));
const subDictRef = ref();

const { crudBinding, crudRef, crudExpose } = useFs({ createCrudOptions, context: { subDictRef } });
const del = (row: any, id: number) => {
	confirmDelete(DelObj(row.id), '字典', () => crudExpose.doRefresh());
};
// 页面打开后获取列表数据
onMounted(() => {
	crudExpose.doRefresh();
});
</script>
