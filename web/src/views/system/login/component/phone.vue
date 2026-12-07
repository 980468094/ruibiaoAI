<template>
	<el-form ref="formRef" size="large" class="login-content-form" :model="state.ruleForm" :rules="rules">
		<el-form-item prop="mobile" style="padding: 0 7%;">
			<el-input type="text" maxlength="11" placeholder="请输入手机号" v-model="ruleForm.mobile" clearable autocomplete="off">
				<template #prefix>
					<el-icon class="el-input__icon" style="font-size: 20px;"><ele-Iphone /></el-icon>
				</template>
			</el-input>
		</el-form-item>
		<el-form-item prop="code" style="padding: 0 7%;">
			<el-col :span="15">
				<el-input type="text" maxlength="6" placeholder="请输入短信验证码" v-model="ruleForm.code" clearable autocomplete="off">
					<template #prefix>
						<el-icon class="el-input__icon" style="font-size: 20px;"><ele-Message /></el-icon>
					</template>
				</el-input>
			</el-col>
			<el-col :span="1"></el-col>
			<el-col :span="8">
				<el-button class="login-content-captcha" :disabled="state.countdown > 0 || state.sending" :loading="state.sending" @click="sendCode">
					{{ state.countdown > 0 ? `${state.countdown}s` : '获取验证码' }}
				</el-button>
			</el-col>
		</el-form-item>
		<el-form-item v-if="isShowCaptcha" prop="captcha" style="padding: 0 5%;">
			<el-col :span="15">
				<el-input type="text" maxlength="4" placeholder="请输入图片验证码" v-model="ruleForm.captcha" clearable autocomplete="off" />
			</el-col>
			<el-col :span="1"></el-col>
			<el-col :span="8">
				<el-button class="login-content-captcha">
					<el-image :src="ruleForm.captchaImgBase" @click="refreshCaptcha" />
				</el-button>
			</el-col>
		</el-form-item>
		<el-form-item style="padding: 0 7%;">
			<el-button type="primary" plain class="login-content-submit" @keyup.enter="loginClick" @click="loginClick" :loading="state.loading">
				<span>登录 / 注册</span>
			</el-button>
			<div class="login-tip">未注册的手机号验证通过后将自动注册</div>
		</el-form-item>
	</el-form>
</template>

<script lang="ts">
import { reactive, computed, onMounted, onUnmounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { FormInstance, FormRules, ElMessage } from 'element-plus';
import { useI18n } from 'vue-i18n';
import Cookies from 'js-cookie';
import { initFrontEndControlRoutes } from '/@/router/frontEnd';
import { Session } from '/@/utils/storage';
import { formatAxis } from '/@/utils/formatTime';
import { NextLoading } from '/@/utils/loading';
import * as loginApi from '/@/views/system/login/api';
import { SystemConfigStore } from '/@/stores/systemConfig';
import { useLoginModal } from '/@/stores/loginModal';
import { errorMessage } from '/@/utils/message';

export default {
	name: 'loginPhone',
	setup() {
		const { t } = useI18n();
		const route = useRoute();
		const router = useRouter();
		const formRef = ref<FormInstance>();
		const state = reactive({
			loading: false,
			sending: false,
			countdown: 0,
			timer: null as any,
			ruleForm: {
				mobile: '',
				code: '',
				captcha: '',
				captchaKey: '',
				captchaImgBase: '',
			},
		});

		const isShowCaptcha = computed(() => !!SystemConfigStore().systemConfig['base.captcha_state']);

		// 后端业务错误统一为 { code, msg }，HTTP 4xx 时在 response.data 里
		const pickError = (err: any, fallback: string) => {
			return err?.response?.data?.msg || err?.msg || fallback;
		};

		const rules = reactive<FormRules>({
			mobile: [
				{ required: true, message: '请填写手机号', trigger: 'blur' },
				{ pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' },
			],
			code: [
				{ required: true, message: '请填写短信验证码', trigger: 'blur' },
				{ pattern: /^\d{6}$/, message: '验证码为 6 位数字', trigger: 'blur' },
			],
		});

		const getCaptcha = async () => {
			if (!isShowCaptcha.value) return;
			loginApi.getCaptcha().then((ret: any) => {
				state.ruleForm.captchaImgBase = ret.data.image_base;
				state.ruleForm.captchaKey = ret.data.key;
			});
		};
		const refreshCaptcha = () => {
			state.ruleForm.captcha = '';
			getCaptcha();
		};

		const startCountdown = () => {
			state.countdown = 60;
			state.timer = setInterval(() => {
				state.countdown -= 1;
				if (state.countdown <= 0) clearInterval(state.timer);
			}, 1000);
		};

		const sendCode = async () => {
			if (!/^1[3-9]\d{9}$/.test(state.ruleForm.mobile)) {
				errorMessage('请先填写正确的手机号');
				return;
			}
			if (isShowCaptcha.value && !state.ruleForm.captcha) {
				errorMessage('请先填写图片验证码');
				return;
			}
			state.sending = true;
			try {
				const res: any = await loginApi.sendSmsCode({
					mobile: state.ruleForm.mobile,
					captcha: state.ruleForm.captcha,
					captchaKey: state.ruleForm.captchaKey,
				});
				if (res.code === 2000) {
					ElMessage.success('验证码已发送');
					startCountdown();
					refreshCaptcha();
					if (res.data?.dev_code) {
						// 仅本地 mock 模式返回，方便联调
						ElMessage.warning(`本地调试验证码：${res.data.dev_code}`);
					}
				}
			} catch (err) {
				errorMessage(pickError(err, '验证码发送失败，请稍后重试'));
				refreshCaptcha();
			} finally {
				state.sending = false;
			}
		};

		const loginSuccess = () => {
			// 弹窗登录场景：登录态已生效，主动关闭登录弹窗（布局不会重新挂载，无人代关）
			// 用户信息/字典等基础数据已在 initFrontEndControlRoutes 拉取，此处不再重复请求
			useLoginModal().close();
			const currentTimeInfo = formatAxis(new Date());
			if (route.query?.redirect) {
				// 弹窗登录场景下 redirect 可能不携 params，容错解析，避免 Object.keys(undefined) 报错
				let redirectQuery: any = {};
				try {
					redirectQuery = route.query?.params ? JSON.parse(<string>route.query.params) : {};
				} catch {
					redirectQuery = {};
				}
				router.push({
					path: <string>route.query?.redirect,
					query: redirectQuery,
				});
			} else {
				router.push('/');
			}
			ElMessage.success(`${currentTimeInfo}，${t('message.signInText')}`);
			// 弹窗登录时布局早已挂载，不能再 NextLoading.start()：全屏 loading 无人 done() 会永久卡死。
			// 兜底清理可能残留的 loading 遮罩，保证登录后页面立即可见可交互。
			NextLoading.done();
		};

		const loginClick = async () => {
			if (!formRef.value) return;
			await formRef.value.validate(async (valid: any) => {
				if (!valid) return;
				state.loading = true;
				try {
					const res: any = await loginApi.smsLogin({
						mobile: state.ruleForm.mobile,
						code: state.ruleForm.code,
					});
					if (res.code === 2000) {
						Session.set('token', res.data.access);
						Cookies.set('username', res.data.name);
						await initFrontEndControlRoutes();
						loginSuccess();
					}
				} catch (err) {
					errorMessage(pickError(err, '登录失败，请稍后重试'));
				} finally {
					state.loading = false;
				}
			});
		};

		onMounted(() => {
			getCaptcha();
			SystemConfigStore().getSystemConfigs();
		});
		onUnmounted(() => {
			if (state.timer) clearInterval(state.timer);
		});

		return {
			formRef,
			state,
			ruleForm: state.ruleForm,
			rules,
			isShowCaptcha,
			sendCode,
			refreshCaptcha,
			loginClick,
		};
	},
};
</script>

<style scoped lang="scss">
:deep(.el-input--large) {
	--el-input-height: 8vh;
	font-size: 14px;
}
:deep(.el-input__wrapper) {
	box-shadow: none;
	border-radius: 12px;
}
:deep(.el-input__inner) {
	font-size: 16px;
	font-weight: 400;
	color: #000000;
}
:deep(.el-button + .el-button) {
	margin-left: 0px;
	height: 8vh;
}
.login-content-form {
	margin-top: 10px;
	font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;

	.login-content-captcha {
		width: 100%;
		padding: 0;
		font-weight: bold;
		letter-spacing: 2px;
	}

	.login-content-submit {
		width: 100%;
		letter-spacing: 2px;
		font-weight: 300;
		height: 8vh;
		border: 1px solid rgb(209, 238, 255);
		font-size: 18px;
		color: rgb(42, 168, 238);
		font-weight: 500;
		border-radius: 12px;
	}
	.login-content-submit:hover {
		background-color: #eef6fe;
		border: 1px solid rgb(209, 238, 255);
		color: rgb(42, 168, 238);
	}
	.login-tip {
		width: 100%;
		margin-top: 6px;
		text-align: center;
		font-size: 12px;
		color: #8a94a6;
	}
}
</style>
