<template>
	<el-card>
		<div>
			<el-header>
				<div class="yxt-flex-between">
					<div>
						<el-tag>系统配置:您可以对您的网站进行自定义配置</el-tag>
					</div>
				</div>
			</el-header>
		</div>
		<el-tabs type="border-card" v-model="editableTabsValue">
			<el-tab-pane :key="index" v-for="(item, index) in editableTabs" :label="item.title" :name="item.key">
				<formContent :options="item" :editableTabsItem="item"></formContent>
			</el-tab-pane>
		</el-tabs>
	</el-card>
</template>

<script lang="ts" setup name="config">
import * as api from './api';
import formContent from './components/formContent.vue';
import { ref, onMounted } from 'vue';
let editableTabsValue = ref('base');
let editableTabs: any = ref([]);

const getTabs = () => {
	api
		.GetList({
			limit: 999,
			parent__isnull: true,
		})
		.then((res: any) => {
			editableTabs.value = res.data || [];
		});
};

onMounted(() => {
	getTabs();
});
</script>

<style>
/*用 flex  两边对齐*/
.yxt-flex-between {
	display: flex;
	justify-content: space-between;
}
</style>
