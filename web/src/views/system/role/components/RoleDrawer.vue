<template>
	<el-drawer
		v-model="RoleDrawer.drawerVisible"
		title="权限配置"
		direction="rtl"
		size="80%"
		:close-on-click-modal="false"
		:before-close="RoleDrawer.handleDrawerClose"
		:destroy-on-close="true"
	>
		<template #header>
			<div>
				当前授权角色：
				<el-tag style="margin-right: 20px">{{ RoleDrawer.roleName }}</el-tag>
				<!-- 授权用户的入口统一在角色列表行按钮「授权用户」（searchUsers 抽屉），
				     此处原穿梭框（全量拉用户）已随两套 UI 合并移除 -->
			</div>
		</template>
		<splitpanes class="default-theme" style="height: 100%">
			<pane min-size="20" size="22">
				<div class="pane-box">
					<MenuTreeCom />
				</div>
			</pane>
			<pane min-size="20">
				<div class="pane-box">
					<!-- 列字段权限链路已整体下线（前端消费端本就全部注释），仅保留接口权限 -->
					<MenuBtnCom />
				</div>
			</pane>
		</splitpanes>
	</el-drawer>
</template>

<script setup lang="ts">
import { Splitpanes, Pane } from 'splitpanes';
import 'splitpanes/dist/splitpanes.css';
import { RoleDrawerStores } from '../stores/RoleDrawerStores';
import { defineAsyncComponent } from 'vue';

const MenuTreeCom = defineAsyncComponent(() => import('./RoleMenuTree.vue'));
const MenuBtnCom = defineAsyncComponent(() => import('./RoleMenuBtn.vue'));
const RoleDrawer = RoleDrawerStores(); // 抽屉参数
</script>

<style lang="scss" scoped>
.pane-box {
	width: 100vw; /* 视口宽度 */
	height: 100vh; /* 视口高度 */
	max-width: 100%; /* 确保不超过父元素的宽度 */
	max-height: 100%; /* 确保不超过父元素的高度 */
	overflow: auto; /* 当内容超出容器尺寸时显示滚动条 */
	padding: 10px;
	background-color: #fff;
}
</style>
