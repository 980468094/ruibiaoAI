<template>
	<el-form ref="formRef" size="large" class="login-content-form" :model="state.ruleForm" :rules="rules">
		<el-form-item class="login-animation1" prop="username" style="padding: 0 7%;">
			<el-input type="text" :placeholder="$t('message.account.accountPlaceholder1')" v-model="ruleForm.username"
				clearable autocomplete="off">
				<template #prefix>
					<el-icon class="el-input__icon" style="font-size: 22px;">
						<svg t="1765854801110" class="icon" viewBox="0 0 1024 1024" version="1.1" xmlns="http://www.w3.org/2000/svg" p-id="4657" width="64" height="64"><path d="M512 447.223c-88.224 0-160-71.776-160-160s71.776-160 160-160c88.225 0 160 71.776 160 160s-71.775 160-160 160z m0-256c-52.935 0-96 43.065-96 96s43.065 96 96 96 96-43.065 96-96-43.065-96-96-96zM454.901 870.594c-96.594 0-184.933-3.802-231.263-49.955C203.308 800.386 193 774.164 193 742.701c0-31.629 10.247-62.812 30.457-92.686 17.978-26.573 42.908-50.741 74.098-71.833C359.256 536.46 437.418 512.53 512 512.53c74.55 0 152.55 23.943 214.002 65.691 31.05 21.094 55.861 45.273 73.746 71.867C819.822 679.937 830 711.096 830 742.701c0 31.552-10.317 57.827-30.664 78.097-50.714 50.521-151.822 50.128-258.88 49.723a7395.45 7395.45 0 0 0-56.914-0.001c-9.605 0.037-19.163 0.074-28.641 0.074zM512 806.447c9.567 0 19.149 0.037 28.701 0.073 49.52 0.191 96.284 0.37 135.808-4.396 38.418-4.633 64.546-13.604 77.659-26.668 5.079-5.06 11.832-13.96 11.832-32.755 0-38.089-27.688-78.744-75.963-111.54C638.933 596.442 574.04 576.53 512 576.53c-126.309 0-255 83.862-255 166.171 0 18.675 6.738 27.547 11.807 32.596 32.045 31.922 128.975 31.55 214.491 31.224 9.556-0.037 19.139-0.074 28.702-0.074z" fill="#2c2c2c" p-id="4658"></path></svg>
					</el-icon>
				</template>
			</el-input>
		</el-form-item>
		<el-form-item class="login-animation2" prop="password"  style="padding: 0 7%;">
			<el-input :type="isShowPassword ? 'text' : 'password'" :placeholder="$t('message.account.accountPlaceholder2')"
				v-model="ruleForm.password">
				<template #prefix>
					<el-icon class="el-input__icon" style="font-size: 22px;padding: 0 3px;"><svg t="1765855664284" class="icon" viewBox="0 0 1024 1024" version="1.1" xmlns="http://www.w3.org/2000/svg" p-id="40621" width="64" height="64"><path d="M696.781955 406.660287H326.518113a104.989747 104.989747 0 0 1-104.989747-104.989747v-29.397129A272.273411 272.273411 0 0 1 493.801777 0h35.696514a272.273411 272.273411 0 0 1 272.273411 272.273411v29.397129a104.989747 104.989747 0 0 1-104.989747 104.989747zM493.801777 69.993165a202.280246 202.280246 0 0 0-202.280246 202.280246v29.397129a34.996582 34.996582 0 0 0 34.996582 34.996582h370.263842a34.996582 34.996582 0 0 0 34.996582-34.996582v-29.397129A202.280246 202.280246 0 0 0 530.198223 69.993165z" fill="#2c2c2c" p-id="40622"></path><path d="M625.388927 1024H398.611073a343.666439 343.666439 0 1 1 0-687.332878h226.777854a343.666439 343.666439 0 1 1 0 687.332878zM398.611073 406.660287a273.673274 273.673274 0 1 0 0 547.346548h226.777854a273.673274 273.673274 0 1 0 0-547.346548z" fill="#2c2c2c" p-id="40623"></path><path d="M583.393028 604.740943a69.993165 69.993165 0 1 0-102.889952 60.194122V769.924812a34.996582 34.996582 0 0 0 69.993165 0V664.235133a69.993165 69.993165 0 0 0 32.896787-59.49419z" fill="#2c2c2c" p-id="40624"></path></svg></el-icon>
				</template>
				<!-- <template #suffix>
					<i class="iconfont el-input__icon login-content-password"
						:class="isShowPassword ? 'icon-yincangmima' : 'icon-xianshimima'"
						@click="isShowPassword = !isShowPassword">
					</i>
				</template> -->
			</el-input>
		</el-form-item>
		<el-form-item class="login-animation3" v-if="isShowCaptcha" prop="captcha"  style="padding: 0 5%;">
			<el-col :span="15">
				<el-input type="text" maxlength="4" :placeholder="$t('message.account.accountPlaceholder3')"
					v-model="ruleForm.captcha" clearable autocomplete="off">
					<template #prefix>
						<el-icon class="el-input__icon" style="color: #2c2c2c;"><ele-Position /></el-icon>
					</template>
				</el-input>
			</el-col>
			<el-col :span="1"></el-col>
			<el-col :span="8">
				<el-button class="login-content-captcha">
					<el-image :src="ruleForm.captchaImgBase" @click="refreshCaptcha" />
				</el-button>
			</el-col>
		</el-form-item>
		<el-form-item class="login-animation4" style="padding: 0 7%;">
			<el-button type="primary" plain class="login-content-submit"  @keyup.enter="loginClick" @click="loginClick"
				:loading="loading.signIn">
				<span>{{ $t('message.account.accountBtnText') }}</span>
			</el-button>
			
		</el-form-item>
	
	</el-form>
</template>

<script lang="ts">
import { toRefs, reactive, defineComponent, computed, onMounted, onUnmounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { FormInstance, FormRules, ElMessageBox,ElMessage } from 'element-plus';
import { useI18n } from 'vue-i18n';
import Cookies from 'js-cookie';
import { storeToRefs } from 'pinia';
import { initFrontEndControlRoutes } from '/@/router/frontEnd';
import { Session } from '/@/utils/storage';
import { formatAxis } from '/@/utils/formatTime';
import { NextLoading } from '/@/utils/loading';
import * as loginApi from '/@/views/system/login/api';
import { useUserInfo } from '/@/stores/userInfo';
import { SystemConfigStore } from '/@/stores/systemConfig';
import { useLoginModal } from '/@/stores/loginModal';
import { errorMessage } from '/@/utils/message';

export default defineComponent({
	name: 'loginAccount',
	setup() {
		const { t } = useI18n();
		const { userInfos } = storeToRefs(useUserInfo());
		const route = useRoute();
		const router = useRouter();
		const state = reactive({
			isShowPassword: false,
			ruleForm: {
				username: '',
				password: '',
				captcha: '',
				captchaKey: '',
				captchaImgBase: '',
			},
			loading: {
				signIn: false,
			},
		});
const open = () => {
  ElMessageBox.alert('请拨打电话13800138000联系管理员修改密码', '忘记密码？', {
    // if you want to disable its autofocus
    // autofocus: false,
    confirmButtonText: '确定',
    callback: (action: Action) => {
    
    },
  })
}
		const rules = reactive<FormRules>({
			username: [
				{ required: true, message: '请填写账号', trigger: 'blur' },
			],
			password: [
				{
					required: true,
					message: '请填写密码',
					trigger: 'blur',
				},
			],
			captcha: [
				{
					required: true,
					message: '请填写验证码',
					trigger: 'blur',
				},
			],
		})
		const formRef = ref();
		// 时间获取
		const currentTime = computed(() => {
			return formatAxis(new Date());
		});
		// 是否关闭验证码
		const isShowCaptcha = computed(() => {
			return SystemConfigStore().systemConfig['base.captcha_state'];
		});

		const getCaptcha = async () => {
			loginApi.getCaptcha().then((ret: any) => {
				state.ruleForm.captchaImgBase = ret.data.image_base;
				state.ruleForm.captchaKey = ret.data.key;
			});
		};
		const refreshCaptcha = async () => {
      state.ruleForm.captcha=''
			loginApi.getCaptcha().then((ret: any) => {
				state.ruleForm.captchaImgBase = ret.data.image_base;
				state.ruleForm.captchaKey = ret.data.key;
			});
		};
		const loginClick = async () => {
			if (!formRef.value) return
			await formRef.value.validate(async (valid: any) => {
				if (valid) {
					state.loading.signIn = true;
					try {
						// 密码口径（2026-09 收口）：前端统一提交明文，后端 login.py 内 md5 后校验
						const res: any = await loginApi.login({ ...state.ruleForm });
						if (res.code === 2000) {
							Session.set('token', res.data.access);
							Cookies.set('username', res.data.name);
							// 业务菜单为前端固定静态路由，登录后直接初始化
							// （用户信息/字典/系统配置/按钮权限/部门已在其中拉取，loginSuccess 不再重复请求）
							await initFrontEndControlRoutes();
							// 执行完路由初始化，再执行 loginSuccess
							loginSuccess();
						}
					} catch (err: any) {
						// 登录错误之后，刷新验证码
						refreshCaptcha();
					} finally {
						state.loading.signIn = false;
					}
				} else {
					errorMessage("请填写登录信息")
				}
			})

		};

		// 登录成功后的跳转
		const loginSuccess = () => {
			// 弹窗登录场景：登录态已生效，主动关闭登录弹窗（布局不会重新挂载，无人代关）
			useLoginModal().close();
			// 初始化登录成功时间问候语
			let currentTimeInfo = currentTime.value;
			// 登录成功，跳到转首页
			// 如果是复制粘贴的路径，非首页/登录页，那么登录成功后重定向到对应的路径中
			if (route.query?.redirect) {
				// 弹窗登录场景下 redirect 可能不携 params，这里容错解析，避免 Object.keys(undefined) 报错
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
			// 登录成功提示
			const signInText = t('message.signInText');
			ElMessage.success(`${currentTimeInfo}，${signInText}`);
			// 弹窗登录时布局早已挂载（defaults/main 的 onMounted 不会再触发），
			// 此处不能再 NextLoading.start()：全屏 loading 无人 done() 会永久卡死并把应用顶出视口。
			// 兜底清理可能残留的 loading 遮罩，保证登录后页面立即可见可交互。
			NextLoading.done();
		};
		onMounted(() => {
			getCaptcha();
			//获取系统配置
			SystemConfigStore().getSystemConfigs();
		});


		return {
			open,
			refreshCaptcha,
			loginClick,
			loginSuccess,
			isShowCaptcha,
			state,
			formRef,
			rules,
			...toRefs(state),
		};
	},
});
</script>

<style scoped lang="scss">
:deep(.el-input--large) {
    --el-input-height: 8vh;
    font-size: 14px;
}
:deep(.el-input__wrapper) {
    box-shadow:none;
	border-radius: 12px;
}
:deep(.el-input__inner) {
   font-size: 16px;
   font-weight: 400;
   color: #000000;
}

:deep(.el-button+.el-button){
	margin-left: 0px;
	height: 8vh;
}
.login-content-form {
	margin-top: 10px;
font-family: system-ui,-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica Neue,Arial,sans-serif;
	@for $i from 1 through 4 {
		.login-animation#{$i} {
			opacity: 0;
			animation-name: error-num;
			animation-duration: 0.5s;
			animation-fill-mode: forwards;
			animation-delay: calc($i/10) + s;
		}
	}

	.login-content-password {
		display: inline-block;
		width: 20px;
		cursor: pointer;

		&:hover {
			color: #909399;
		}
	}

	.login-content-captcha {
		width: 100%;
		padding: 0;
		font-weight: bold;
		letter-spacing: 5px;
	}

	.login-content-submit {
		width: 100%;
		letter-spacing: 2px;
		font-weight: 300;
		margin-top: -10px;
		height: 8vh;
		border: 1px solid rgb(209, 238, 255);
		font-size: 18px;
		color: rgb(42, 168, 238);
		font-weight: 500;
		font-family: "Source Han Sans";
		border-radius: 12px;
	}
	.login-content-submit:hover {
		background-color: #eef6fe;
		border: 1px solid rgb(209, 238, 255);
		color: rgb(42, 168, 238);
	}
}
</style>
