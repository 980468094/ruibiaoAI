<template>
	<el-dialog
		:model-value="modelValue"
		width="440px"
		align-center
		append-to-body
		:close-on-click-modal="true"
		:close-on-press-escape="true"
		:show-close="true"
		class="login-dialog"
		@update:model-value="(v: boolean) => emit('update:modelValue', v)"
	>
		<div class="login-dialog-inner">
			<div class="login-dialog-accent"></div>
			<div class="login-dialog-brand">
				<img :src="logoMark" class="brand-mark" alt="睿标AI" />
				<span class="brand-title">{{ siteTitle }}</span>
			</div>
			<p class="login-dialog-sub">登录后即可使用 AI 标书编写等全部功能</p>

			<div class="login-dialog-form">
				<el-tabs v-if="smsEnabled" v-model="activeTab" class="login-tabs" stretch>
					<el-tab-pane label="账号密码" name="account">
						<Account />
					</el-tab-pane>
					<el-tab-pane label="手机验证码" name="phone">
						<Phone />
					</el-tab-pane>
				</el-tabs>
				<Account v-else />
			</div>

			<AgreementTip class="login-dialog-agreement" />
		</div>
	</el-dialog>
</template>

<script setup lang="ts" name="loginDialog">
import { defineAsyncComponent, computed, ref, watch } from 'vue';
import { storeToRefs } from 'pinia';
import logoMark from '/@/assets/logo-mark.png';
import { SystemConfigStore } from '/@/stores/systemConfig';
import * as loginApi from '/@/views/system/login/api';
import AgreementTip from '/@/views/system/login/component/AgreementTip.vue';

const Account = defineAsyncComponent(() => import('/@/views/system/login/component/account.vue'));
const Phone = defineAsyncComponent(() => import('/@/views/system/login/component/phone.vue'));

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{ (e: 'update:modelValue', v: boolean): void }>();

// 登录方式页签：仅当后端开启短信登录时展示切换（与独立登录页口径一致）
const activeTab = ref('account');
const smsEnabled = ref(false);

const systemConfigStore = SystemConfigStore();
const { systemConfig } = storeToRefs(systemConfigStore);
const siteTitle = computed(() => systemConfig.value['base.web_title'] || '睿标AI');

// 弹窗每次打开时主动拉取配置（父级触发，避免依赖异步子组件生命周期造成时序竞争）
const onOpen = () => {
	systemConfigStore.getSystemConfigs();
	loginApi
		.getSmsConfig()
		.then((ret: any) => {
			smsEnabled.value = !!ret?.data?.enabled;
		})
		.catch(() => {
			smsEnabled.value = false;
		});
};

// 用 watch 监听可见性而非 el-dialog @open（后者依赖过渡完成事件，守卫冷启动直接打开时可能不触发），
// immediate 保证挂载即为打开态（如未登录操作功能被守卫弹窗）也能拉取配置、加载两个页签
watch(
	() => props.modelValue,
	(v) => {
		if (v) onOpen();
	},
	{ immediate: true }
);
</script>

<style scoped lang="scss">
.login-dialog-inner {
	position: relative;
	padding: 30px 30px 24px;
	font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
}

.login-dialog-accent {
	position: absolute;
	top: 0;
	left: 0;
	right: 0;
	height: 4px;
	background: linear-gradient(90deg, #1d6fd6, #38bdf8 55%, #fe8d00);
}

.login-dialog-brand {
	display: flex;
	align-items: center;
	justify-content: center;
	gap: 10px;

	.brand-mark {
		height: 40px;
		width: auto;
	}

	.brand-title {
		font-size: 23px;
		font-weight: 700;
		letter-spacing: 1px;
		color: #16324f;
	}
}

.login-dialog-sub {
	margin: 8px 0 4px;
	text-align: center;
	font-size: 13px;
	color: #8a94a6;
}

.login-dialog-form {
	margin-top: 6px;
}

.login-dialog-agreement {
	margin-top: 14px;
}

.login-tabs {
	:deep(.el-tabs__header) {
		margin-bottom: 4px;
	}

	:deep(.el-tabs__item) {
		font-size: 15px;
	}
}
</style>

<style lang="scss">
/* 弹窗外壳与表单字段样式（非 scoped，作用于 append-to-body 的 dialog 及复用登录组件内部元素） */
.login-dialog {
	border-radius: 18px;
	overflow: hidden;
	box-shadow: 0 24px 70px rgba(10, 31, 60, 0.28);

	.el-dialog__header {
		padding: 0;
		margin: 0;
	}

	.el-dialog__headerbtn {
		top: 14px;
		right: 14px;
		width: 30px;
		height: 30px;
		z-index: 2;

		.el-dialog__close {
			font-size: 18px;
			color: #9aa7ba;

			&:hover {
				color: #1d6fd6;
			}
		}
	}

	.el-dialog__body {
		padding: 0;
	}

	/* 让复用的登录组件输入框在白底弹窗中清晰可见 */
	.el-input__wrapper {
		background-color: #f4f7fb;
		box-shadow: 0 0 0 1px #e3e9f2 inset !important;
		transition: box-shadow 0.2s ease, background-color 0.2s ease;

		&.is-focus {
			background-color: #fff;
			box-shadow: 0 0 0 1px #1d6fd6 inset !important;
		}
	}

	/* 主操作按钮升级为实心渐变，强化弹窗内的登录 CTA */
	.login-content-submit {
		background: linear-gradient(135deg, #1d6fd6, #2f80ed) !important;
		border: none !important;
		color: #fff !important;
		box-shadow: 0 8px 20px rgba(29, 111, 214, 0.28);
		transition: transform 0.15s ease, box-shadow 0.2s ease, filter 0.2s ease;

		&:hover {
			background: linear-gradient(135deg, #1d6fd6, #2f80ed) !important;
			color: #fff !important;
			filter: brightness(1.05);
			box-shadow: 0 10px 24px rgba(29, 111, 214, 0.36);
		}

		&:active {
			transform: translateY(1px);
		}
	}
}
</style>