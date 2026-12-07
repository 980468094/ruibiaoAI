<template>
	<fs-page>
		<fs-crud ref="crudRef" v-bind="crudBinding"> 
			<template #cell-rowHandle-right="scope">
				<el-button @click="del(scope.row, scope.row.id)" class="row-handle-btn" type="danger" link  v-auth="'role:Delete'">删除</el-button>
			</template>
		</fs-crud>
		<PermissionDrawerCom />
		<RoleUser ref="RoleUserRef" />
	</fs-page>
</template>

<script lang="ts" setup name="role">
import { defineAsyncComponent, onMounted, ref} from 'vue';
import { useFs } from '@fast-crud/fast-crud';
import { createCrudOptions } from './crud';
import { RoleDrawerStores } from './stores/RoleDrawerStores';
import { RoleMenuBtnStores } from './stores/RoleMenuBtnStores';
import { RoleUserStores } from './stores/RoleUserStores';
import { DelObj } from './api';
import { ElMessage } from 'element-plus';
import { confirmDelete } from '/@/utils/confirmDelete';
const del = (row: any, id: number) => {
	confirmDelete(DelObj(row.id), '角色', () => crudExpose.doRefresh());
};
const RoleUser = defineAsyncComponent(() => import('./components/searchUsers/index.vue'));
const RoleUserRef = ref();

const PermissionDrawerCom = defineAsyncComponent(() => import('./components/RoleDrawer.vue'));

const RoleDrawer = RoleDrawerStores(); // 角色-抽屉
const RoleMenuBtn = RoleMenuBtnStores(); // 角色-菜单
const RoleUserDrawer = RoleUserStores(); // 授权用户抽屉参数

const { crudBinding, crudRef, crudExpose } = useFs({
	createCrudOptions,
	context: { RoleDrawer, RoleMenuBtn, RoleUserDrawer, RoleUserRef },
});

// 页面打开后刷新列表
onMounted(async () => {
	crudExpose.doRefresh();
});
</script>
