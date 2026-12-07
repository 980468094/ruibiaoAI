<template>
	<div class="agreement-tip">
		登录即表示同意
		<a :href="agreementUrl || undefined" target="_blank" rel="noopener" :class="{ 'is-disabled': !agreementUrl }">《用户协议》</a>
		和
		<a :href="privacyUrl || undefined" target="_blank" rel="noopener" :class="{ 'is-disabled': !privacyUrl }">《隐私政策》</a>
	</div>
</template>

<script setup lang="ts" name="agreementTip">
// 协议外链占位：公司官网协议页尚未提供，URL 留空时链接不可点击；上线后将真实地址填入此处
const agreementUrl = ''; // TODO: 《用户协议》页面地址
const privacyUrl = ''; // TODO: 《隐私政策》页面地址
</script>

<style scoped lang="scss">
.agreement-tip {
	width: 100%;
	text-align: center;
	font-size: 12px;
	line-height: 1.7;
	color: #8a94a6;

	a {
		color: var(--el-color-primary);
		text-decoration: none;
		cursor: pointer;

		&.is-disabled {
			cursor: default;
		}

		&:hover {
			text-decoration: underline;
		}
	}
}
</style>