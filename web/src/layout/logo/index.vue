<template>
	<div class="layout-logo" v-if="setShowLogo" @click="onThemeConfigChange">
		<img :src="logoMark" class="layout-logo-mark" alt="长景留晶" />
		<span class="layout-logo-title">{{ displayTitle }}</span>
	</div>
</template>

<script setup lang="ts" name="layoutLogo">
import { computed } from 'vue';
import { storeToRefs } from 'pinia';
import { useThemeConfig } from '/@/stores/themeConfig';
import { SystemConfigStore } from '/@/stores/systemConfig';
import logoMark from '/@/assets/logo-mark.png';
// 定义变量内容
const storesThemeConfig = useThemeConfig();
const { themeConfig } = storeToRefs(storesThemeConfig);
const systemConfigStore = SystemConfigStore();
const { systemConfig } = storeToRefs(systemConfigStore);

// 优先使用系统配置的网页标题，回退到 themeConfig
const displayTitle = computed(() => {
	return systemConfig.value?.['base.web_title'] || themeConfig.value.globalTitle;
});

// 设置 logo 的显示。classic 经典布局默认显示 logo
const setShowLogo = computed(() => {
	let { isCollapse, layout } = themeConfig.value;
	return !isCollapse || layout === 'classic' || document.body.clientWidth < 1000;
});
// logo 点击实现菜单展开/收起
const onThemeConfigChange = () => {
	if (themeConfig.value.layout === 'transverse') return false;
	themeConfig.value.isCollapse = !themeConfig.value.isCollapse;
};
</script>

<style scoped lang="scss">
.layout-logo {
	width: 220px;
	height: 50px;
	display: flex;
	align-items: center;
	gap: 10px;
	// justify-content: center;
	padding-left: 20px;
	box-shadow: rgb(0 21 41 / 2%) 0px 1px 4px;
	color: var(--el-color-primary);
	font-size: 16px;
	cursor: pointer;
	animation: logoAnimation 0.3s ease-in-out;

	&-mark {
		height: 30px;
		width: auto;
		flex-shrink: 0;
	}

	&-title {
		font-size: 22px;
		font-weight: 600;
		color: var(--el-text-color-primary);
		white-space: nowrap;
		display: inline-block;
		letter-spacing: 1px;
	}

	&:hover {
		&-title {
			color: var(--el-color-primary);
		}
	}
}
</style>
