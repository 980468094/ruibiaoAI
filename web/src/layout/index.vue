<template>
	<component :is="layouts[themeConfig.layout]" />
	<!-- 全局登录弹窗：未登录产品主页上由顶栏「登录」或操作功能触发 -->
	<LoginDialog v-model="loginVisible" />
	<!-- 全局客服入口：右下角常驻，扫码添加企业微信 -->
	<ServiceEntry />
</template>

<script setup lang="ts" name="layout">
import { onBeforeMount, onMounted, onUnmounted, defineAsyncComponent } from 'vue';
import { useRoute } from 'vue-router';
import { storeToRefs } from 'pinia';
import { useThemeConfig } from '/@/stores/themeConfig';
import { Local } from '/@/utils/storage';
import mittBus from '/@/utils/mitt';
import { useLoginModal } from '/@/stores/loginModal';
import LoginDialog from '/@/views/system/login/LoginDialog.vue';
import ServiceEntry from '/@/layout/component/serviceEntry.vue';

// 引入组件
const layouts: any = {
	defaults: defineAsyncComponent(() => import('/@/layout/main/defaults.vue')),
	classic: defineAsyncComponent(() => import('/@/layout/main/classic.vue')),
	transverse: defineAsyncComponent(() => import('/@/layout/main/transverse.vue')),
	columns: defineAsyncComponent(() => import('/@/layout/main/columns.vue')),
};

// 定义变量内容
const storesThemeConfig = useThemeConfig();
const { themeConfig } = storeToRefs(storesThemeConfig);

// 登录弹窗状态（全局 store）：守卫/顶栏 open() 后响应式弹出
const route = useRoute();
const loginModal = useLoginModal();
const { visible: loginVisible } = storeToRefs(loginModal);

// 窗口大小改变时(适配移动端)
const onLayoutResize = () => {
	if (!Local.get('oldLayout')) Local.set('oldLayout', themeConfig.value.layout);
	const clientWidth = document.body.clientWidth;
	if (clientWidth < 1000) {
		themeConfig.value.isCollapse = false;
		mittBus.emit('layoutMobileResize', {
			layout: 'defaults',
			clientWidth,
		});
	} else {
		mittBus.emit('layoutMobileResize', {
			layout: Local.get('oldLayout') ? Local.get('oldLayout') : themeConfig.value.layout,
			clientWidth,
		});
	}
};
// 页面加载前
onBeforeMount(() => {
	onLayoutResize();
	window.addEventListener('resize', onLayoutResize);
});
// 会话过期（401）会整页重载到 /documentSet?login=1，冷启动时在此提示登录
onMounted(() => {
	if (route.query.login === '1') loginModal.open();
});
// 页面卸载时
onUnmounted(() => {
	window.removeEventListener('resize', onLayoutResize);
});
</script>
