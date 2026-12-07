<template>
	<div class="login-container flex z-10">
		<div class="login-left">

			<!-- <img :src="loginMain" class="login-left-waves" /> -->
		</div>
		<div class="login-right flex z-10">
			<div class="login-right-warp flex-margin">
				<span class="login-right-warp-one"></span>
				<span class="login-right-warp-two"></span>
				<div class="login-right-warp-mian">

					<!-- <div class="login-right-warp-main-title">登录</div> -->


					<div class="login-right-warp-main-form" style="align-items: center;display: flex;flex-direction: column;">
						<div class="login-brand">
							<img :src="logoMark" class="login-brand-mark" alt="睿标AI" />
							<span class="login-brand-title">{{ siteTitle }}</span>
						</div>
						<div style="width: 100%;margin-top: 10px;">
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
						<!-- 协议提示：两种登录方式共用，登录即视为同意（无强制勾选） -->
						<AgreementTip style="margin-top: 12px;" />
					</div>
				</div>
			</div>
		</div>
		<!-- 页脚版权 / 备案 / 帮助 / 隐私 / 条款区块已下线，与之一并移除了对应的系统配置项
			（原「登录页配置」分类已整体删除）。如需恢复合规信息展示，请在此处重建页脚，
			文案直接硬编码在此文件中。 -->
	</div>
</template>

<script setup lang="ts" name="loginIndex">
import { defineAsyncComponent, onMounted, computed, ref } from 'vue';
import { storeToRefs } from 'pinia';
import { NextLoading } from '/@/utils/loading';
import logoMark from '/@/assets/logo-mark.png';
import { SystemConfigStore } from '/@/stores/systemConfig'
import * as loginApi from '/@/views/system/login/api';
// 引入组件
const Account = defineAsyncComponent(() => import('/@/views/system/login/component/account.vue'));
const Phone = defineAsyncComponent(() => import('/@/views/system/login/component/phone.vue'));
import AgreementTip from '/@/views/system/login/component/AgreementTip.vue';

// 登录方式页签：仅当后端开启短信登录时展示切换
const activeTab = ref('account');
const smsEnabled = ref(false);

const systemConfigStore = SystemConfigStore()
const { systemConfig } = storeToRefs(systemConfigStore)
const getSystemConfig = computed(() => {
	return systemConfig.value
})

// 登录页品牌标题：优先使用系统配置中的网页标题（base.web_title），未配置时回退默认文案
const siteTitle = computed(() => {
	return getSystemConfig.value['base.web_title'] || '睿标AI'
});

// 页面加载时
onMounted(() => {
	NextLoading.done();
	// 主动拉取系统配置，确保品牌标题及时更新（不依赖子组件异步加载时序）
	systemConfigStore.getSystemConfigs();
	// 短信登录开关：关闭时保持原有账号密码登录界面
	loginApi.getSmsConfig().then((ret: any) => {
		smsEnabled.value = !!ret?.data?.enabled;
	}).catch(() => {
		smsEnabled.value = false;
	});
});
</script>

<style scoped lang="scss">
.login-container {
	height: 100%;
    background:url('/@/assets/img/login.jpg') no-repeat;
	justify-content: right;
	background-size: 100% 100%;
	padding-right: calc(50px + 3.7vw);
	.login-left{
		position: absolute;
		top: 20px;
		left: 20px;
	}
	.login-bm{
		position: absolute;
		bottom: 5%;
		left: 50%;
		transform: translate(-50%, -50%);
		font-size: 12px;
		color: #fff;
	}
	//align-items: center;
	.login-right {
		width: calc(-50px + 30vw);
		position: absolute;
		top:47%;
		transform: translateY(-50%);
		min-height: calc(-10px + 65.5vh);
		border-radius: 20px;
		background-color: #ffffff95;
    	border: 1px solid #135fab70;
		// padding-top:20px;
		.login-right-warp {
			border-radius: 3px;
			width: 100%;
			height: 100%;
			position: relative;
			overflow: hidden;
			.login-right-warp-one,
			.login-right-warp-two {
				position: absolute;
				display: block;
				width: inherit;
				height: inherit;

				&::before,
				&::after {
					content: '';
					position: absolute;
					z-index: 1;
				}
			}
			.login-right-warp-mian {
				display: flex;
				flex-direction: column;
				height: 100%;

				.login-right-warp-main-title {
					height: 130px;
					line-height: 130px;
					font-size: 27px;
					text-align: center;
					letter-spacing: 3px;
					animation: logoAnimation 0.3s ease;
					animation-delay: 0.3s;
					color: var(--el-text-color-primary);
				}

				.login-right-warp-main-form {
					flex: 1;
				    //padding: 0 30px 30px;

					.login-brand {
						display: flex;
						align-items: center;
						justify-content: center;
						gap: 12px;
						padding-top: 18px;

						&-mark {
							height: 46px;
							width: auto;
							flex-shrink: 0;
						}

						&-title {
							font-size: 26px;
							font-weight: 600;
							letter-spacing: 2px;
							color: rgb(38, 50, 65);
							font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
						}
					}
				}
			}
		}
	}

	.login-tabs {
		padding: 0 4%;
		:deep(.el-tabs__header) {
			margin-bottom: 6px;
		}
		:deep(.el-tabs__item) {
			font-size: 15px;
		}
	}

	.login-authorization {
		position: fixed;
		bottom: 30px;
		left: 0;
		right: 0;
		text-align: center;

		p {
			font-size: 14px;
			color: rgba(0, 0, 0, 0.5);
		}

		a {
			color: var(--el-color-primary);
			margin: 0 5px;
		}
	}
}
</style>
