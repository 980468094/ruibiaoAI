<template>
	<div class="layout-navbars-container">
		<BreadcrumbIndex />
		<!--
			标签栏（tagsView）已下线：本项目不再展示标签栏，故此处不再挂载。
			组件源码仍保留在 /@/layout/navBars/tagsView/tagsView.vue；
			如需恢复：重新挂载本组件，并把 layout/component/main.vue 的 setMainHeight 恢复为按 isTagsview 取 85px。
		-->
	</div>
</template>

<script setup lang="ts" name="layoutNavBars">
import { defineAsyncComponent } from 'vue';

// 引入组件
const BreadcrumbIndex = defineAsyncComponent(() => import('/@/layout/navBars/breadcrumb/index.vue'));
</script>

<style scoped lang="scss">
.layout-navbars-container {
	display: flex;
	flex-direction: column;
	width: 100%;
	height: 100%;
}
</style>
