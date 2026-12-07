<template>
	<div class="personal layout-pd">
		<!-- 个人信息：资料展示与编辑合并为一张卡片 -->
		<el-card shadow="hover" class="personal-card" :body-style="{ padding: '0' }">
			<div class="personal-banner">
				<div class="personal-avatar">
					<avatarSelector v-model="selectImgVisible" @uploadImg="uploadImg" ref="avatarSelectorRef"></avatarSelector>
					<div class="personal-avatar-badge">
						<el-icon><ele-Camera /></el-icon>
					</div>
				</div>
				<div class="personal-meta">
					<div class="personal-greeting">{{ currentTime }}，{{ state.personalForm.name || state.personalForm.username }}</div>
					<div class="personal-sub">账号：{{ state.personalForm.username }}</div>
					<div class="personal-tags">
						<span class="personal-tags-label">部门</span>
						<el-tag effect="plain" round>{{ state.personalForm.dept_info.dept_name || '暂无部门' }}</el-tag>
						<el-divider direction="vertical" />
						<span class="personal-tags-label">角色</span>
						<el-tag v-for="(item, index) in roleList" :key="index" type="primary" effect="plain" round>{{ item.name }}</el-tag>
						<span v-if="!roleList.length" class="personal-tags-empty">暂无角色</span>
					</div>
				</div>
			</div>
			<div class="personal-body">
				<div class="personal-section-title">基本资料</div>
				<el-form :model="state.personalForm" ref="userInfoFormRef" :rules="rules" size="default" label-width="60px" class="personal-form">
					<el-row :gutter="24">
						<el-col :xs="24" :sm="12">
							<el-form-item label="昵称" prop="name">
								<el-input v-model="state.personalForm.name" placeholder="请输入昵称" clearable></el-input>
							</el-form-item>
						</el-col>
						<el-col :xs="24" :sm="12">
							<el-form-item label="性别">
								<el-select v-model="state.personalForm.gender" placeholder="请选择性别" clearable class="w100">
									<el-option v-for="(item, index) in genderList" :key="index" :label="item.label" :value="item.value"></el-option>
								</el-select>
							</el-form-item>
						</el-col>
						<el-col :xs="24" :sm="12">
							<el-form-item label="手机" prop="mobile">
								<el-input v-model="state.personalForm.mobile" placeholder="请输入手机" clearable></el-input>
							</el-form-item>
						</el-col>
						<el-col :xs="24" :sm="12">
							<el-form-item label="邮箱" prop="email">
								<el-input v-model="state.personalForm.email" placeholder="请输入邮箱" clearable></el-input>
							</el-form-item>
						</el-col>
					</el-row>
					<div class="personal-actions">
						<el-button type="primary" :loading="saving" @click="submitForm">
							<el-icon v-if="!saving"><ele-Position /></el-icon>
							保存修改
						</el-button>
					</div>
				</el-form>
			</div>
		</el-card>

		<!-- 账号安全 -->
		<el-card shadow="hover" class="mt15 personal-card" header="账号安全">
			<div class="personal-safe">
				<div class="personal-safe-item">
					<div class="personal-safe-icon is-primary">
						<el-icon><ele-Lock /></el-icon>
					</div>
					<div class="personal-safe-info">
						<div class="personal-safe-label">账户密码</div>
						<div class="personal-safe-value">定期修改密码可以更好地保护账号安全</div>
					</div>
					<el-button text type="primary" @click="passwordFormShow = true">立即修改</el-button>
				</div>
				<div class="personal-safe-item">
					<div class="personal-safe-icon is-success">
						<el-icon><ele-Iphone /></el-icon>
					</div>
					<div class="personal-safe-info">
						<div class="personal-safe-label">密保手机</div>
						<div class="personal-safe-value">{{ maskedMobile }}</div>
					</div>
					<el-tag v-if="state.personalForm.mobile" type="success" effect="light" round>已绑定</el-tag>
					<el-tag v-else type="info" effect="light" round>未绑定</el-tag>
				</div>
				<div class="personal-safe-item">
					<div class="personal-safe-icon is-warning">
						<el-icon><ele-Message /></el-icon>
					</div>
					<div class="personal-safe-info">
						<div class="personal-safe-label">绑定邮箱</div>
						<div class="personal-safe-value">{{ state.personalForm.email || '暂未绑定邮箱' }}</div>
					</div>
					<el-tag v-if="state.personalForm.email" type="success" effect="light" round>已绑定</el-tag>
					<el-tag v-else type="info" effect="light" round>未绑定</el-tag>
				</div>
			</div>
		</el-card>
		<!-- 密码修改 -->
		<el-dialog v-model="passwordFormShow" width="440px" class="pwd-dialog" :close-on-click-modal="false" @closed="onPwdDialogClosed">
			<template #header>
				<div class="pwd-header">
					<div class="pwd-header-icon">
						<el-icon :size="18"><ele-Lock /></el-icon>
					</div>
					<div>
						<div class="pwd-header-title">修改密码</div>
						<div class="pwd-header-sub">为了账号安全，修改成功后需要重新登录</div>
					</div>
				</div>
			</template>
			<el-form ref="userPasswordFormRef" :model="userPasswordInfo" label-position="top" :rules="passwordRules" class="pwd-form">
				<el-form-item label="原密码" prop="oldPassword">
					<el-input type="password" v-model="userPasswordInfo.oldPassword" placeholder="初始密码为用户注册手机号" show-password clearable></el-input>
				</el-form-item>
				<el-form-item label="新密码" prop="newPassword">
					<el-input type="password" v-model="userPasswordInfo.newPassword" placeholder="8-30 位，需包含字母和数字" show-password clearable></el-input>
					<div v-if="userPasswordInfo.newPassword" class="pwd-strength">
						<div class="pwd-strength-bars">
							<span
								v-for="i in 3"
								:key="i"
								class="pwd-strength-bar"
								:class="[{ 'is-active': pwdStrength.level >= i }, `is-${pwdStrength.type}`]"
							></span>
						</div>
						<span class="pwd-strength-text" :class="`is-${pwdStrength.type}`">{{ pwdStrength.label }}</span>
					</div>
				</el-form-item>
				<el-form-item label="确认新密码" prop="newPassword2">
					<el-input
						type="password"
						v-model="userPasswordInfo.newPassword2"
						placeholder="请再次输入新密码"
						show-password
						clearable
						@keyup.enter="settingPassword"
					></el-input>
				</el-form-item>
			</el-form>
			<template #footer>
				<el-button @click="passwordFormShow = false">取消</el-button>
				<el-button type="primary" :loading="pwdSaving" @click="settingPassword">确认修改</el-button>
			</template>
		</el-dialog>
	</div>
</template>

<script setup lang="ts" name="personal">
import { reactive, computed, onMounted, ref, defineAsyncComponent } from 'vue';
import { formatAxis } from '/@/utils/formatTime';
import * as api from './api';
import { ElMessage } from 'element-plus';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { useRouter } from 'vue-router';
import { useUserInfo } from '/@/stores/userInfo';
import { successMessage } from '/@/utils/message';
import {dictionary} from "/@/utils/dictionary";
const router = useRouter();

// 头像裁剪组件
const avatarSelector = defineAsyncComponent(() => import('/@/components/avatarSelector/index.vue'));
const avatarSelectorRef = ref(null);
// 当前时间提示语
const currentTime = computed(() => {
	return formatAxis(new Date());
});
const userInfoFormRef = ref();
const rules = reactive({
	name: [{ required: true, message: '请输入昵称', trigger: 'blur' }],
	mobile: [{ pattern: /^1[3-9]\d{9}$/, message: '请输入正确手机号', trigger: 'blur' }],
	email: [{ type: 'email', message: '请输入正确的邮箱地址', trigger: 'blur' }],
});
const saving = ref(false);

let selectImgVisible = ref(false);

const state = reactive<PersonalState>({
	personalForm: {
		avatar: '',
		username: '',
		name: '',
		email: '',
		mobile: '',
		gender: '',
		dept_info: {
			dept_id: 0,
			dept_name: '',
		},
		role_info: [
			{
				id: 0,
				name: '',
			},
		],
	},
});

const genderList = ref();
// 过滤掉初始占位的空角色
const roleList = computed(() => state.personalForm.role_info.filter((item) => item.name));
// 密保手机脱敏展示
const maskedMobile = computed(() => {
	const m = state.personalForm.mobile || '';
	if (!m) return '暂未绑定手机';
	return m.length === 11 ? `${m.slice(0, 3)}****${m.slice(7)}` : m;
});
/**
 * 获取用户个人信息
 */
const getUserInfo = function () {
	api.GetUserInfo({}).then((res: any) => {
		const { data } = res;
    genderList.value = dictionary('gender')
		state.personalForm.avatar = data.avatar || '';
		state.personalForm.username = data.username || '';
		state.personalForm.name = data.name || '';
		state.personalForm.email = data.email || '';
		state.personalForm.mobile = data.mobile || '';
		state.personalForm.gender = data.gender;
		state.personalForm.dept_info.dept_name = data.dept_info.dept_name || '';
		state.personalForm.role_info = data.role_info || [];
	});
};

/**
 * 更新用户信息
 * @param formEl
 */
const submitForm = async () => {
	if (!userInfoFormRef.value) return;
	await userInfoFormRef.value.validate((valid) => {
		if (valid) {
			saving.value = true;
			api.updateUserInfo(state.personalForm)
				.then(() => {
					ElMessage.success('更新成功');
					getUserInfo();
					// 同步顶栏等处的用户信息
					useUserInfo().updateUserInfos();
				})
				.finally(() => {
					saving.value = false;
				});
		} else {
			ElMessage.error('表单验证失败,请检查~');
		}
	});
};

onMounted(() => {
	getUserInfo();
});

/**************************密码修改部分************************/
const passwordFormShow = ref(false);
const userPasswordFormRef = ref();
const userPasswordInfo = reactive({
	oldPassword: '',
	newPassword: '',
	newPassword2: '',
});

const validatePass = (rule, value, callback) => {
	const pwdRegex = new RegExp('(?=.*[0-9])(?=.*[a-zA-Z]).{8,30}');
	if (value === '') {
		callback(new Error('请输入密码'));
	} else if (value === userPasswordInfo.oldPassword) {
		callback(new Error('原密码与新密码一致'));
	} else if (!pwdRegex.test(value)) {
		callback(new Error('您的密码复杂度太低(密码中必须包含字母、数字)'));
	} else {
		if (userPasswordInfo.newPassword2 !== '') {
			userPasswordFormRef.value.validateField('newPassword2');
		}
		callback();
	}
};
const validatePass2 = (rule, value, callback) => {
	if (value === '') {
		callback(new Error('请再次输入密码'));
	} else if (value !== userPasswordInfo.newPassword) {
		callback(new Error('两次输入密码不一致!'));
	} else {
		callback();
	}
};

const passwordRules = reactive({
	oldPassword: [
		{
			required: true,
			message: '请输入原密码',
			trigger: 'blur',
		},
	],
	newPassword: [{ required: true, validator: validatePass, trigger: 'blur' }],
	newPassword2: [{ required: true, validator: validatePass2, trigger: 'blur' }],
});

const pwdSaving = ref(false);
// 新密码强度实时评估：长度达标、字母+数字、更长或含特殊字符各计一分
const pwdStrength = computed(() => {
	const v = userPasswordInfo.newPassword;
	if (!v) return { level: 0, label: '', type: 'weak' };
	let score = 0;
	if (v.length >= 8) score++;
	if (/[a-zA-Z]/.test(v) && /[0-9]/.test(v)) score++;
	if (v.length >= 12 || /[^a-zA-Z0-9]/.test(v)) score++;
	if (score <= 1) return { level: 1, label: '弱', type: 'weak' };
	if (score === 2) return { level: 2, label: '中', type: 'medium' };
	return { level: 3, label: '强', type: 'strong' };
});

/** 弹窗关闭后清空表单与校验状态 */
const onPwdDialogClosed = () => {
	userPasswordInfo.oldPassword = '';
	userPasswordInfo.newPassword = '';
	userPasswordInfo.newPassword2 = '';
	userPasswordFormRef.value?.clearValidate();
};

/**
 * 重新设置密码
 */
const settingPassword = () => {
	userPasswordFormRef.value.validate((valid) => {
		if (valid) {
			pwdSaving.value = true;
			api.UpdatePassword(userPasswordInfo)
				.then(() => {
					ElMessage.success('密码修改成功，即将重新登录');
					passwordFormShow.value = false;
					setTimeout(() => {
						Session.remove('token');
						router.push('/login');
					}, 1000);
				})
				.finally(() => {
					pwdSaving.value = false;
				});
		} else {
			ElMessage.error('表单校验失败，请检查');
		}
	});
};

const uploadImg = (data: any) => {
	let formdata = new FormData();
	formdata.append('file', data);
	api.uploadAvatar(formdata).then((res: any) => {
		if (res.code === 2000) {
			selectImgVisible.value = false;
			state.personalForm.avatar = getBaseURL() + res.data.url;
			api.updateUserInfo(state.personalForm).then((res: any) => {
				successMessage('更新成功');
				getUserInfo();
				useUserInfo().updateUserInfos();
				// @ts-ignore
				avatarSelectorRef.value.updateAvatar(state.personalForm.avatar);
			});
		}
	});
};
</script>

<style scoped lang="scss">
@import '/@/theme/mixins/index.scss';
.personal {
	max-width: 960px;
	margin: 0 auto;
	.personal-card {
		border-radius: 8px;
		overflow: hidden;
	}
	.personal-banner {
		display: flex;
		align-items: center;
		gap: 24px;
		padding: 28px 32px;
		background: radial-gradient(circle at 88% 15%, var(--el-color-primary-light-8), transparent 45%),
			linear-gradient(120deg, var(--el-color-primary-light-9), var(--el-bg-color-overlay) 65%);
		border-bottom: 1px solid var(--el-border-color-lighter);
		.personal-avatar {
			position: relative;
			flex-shrink: 0;
			:deep(.el-avatar) {
				border: 3px solid var(--el-bg-color-overlay);
				box-shadow: var(--el-box-shadow-light);
				background: var(--el-color-primary-light-8);
			}
			.personal-avatar-badge {
				position: absolute;
				right: 2px;
				bottom: 6px;
				width: 28px;
				height: 28px;
				display: flex;
				align-items: center;
				justify-content: center;
				border-radius: 50%;
				background: var(--el-color-primary);
				color: var(--next-color-white);
				font-size: 14px;
				border: 2px solid var(--el-bg-color-overlay);
				pointer-events: none;
			}
		}
		.personal-meta {
			flex: 1;
			min-width: 0;
			.personal-greeting {
				font-size: 20px;
				font-weight: 600;
				color: var(--el-text-color-primary);
				@include text-ellipsis(1);
			}
			.personal-sub {
				margin: 6px 0 12px;
				font-size: 13px;
				color: var(--el-text-color-secondary);
			}
			.personal-tags {
				display: flex;
				align-items: center;
				flex-wrap: wrap;
				gap: 8px;
				.personal-tags-label {
					font-size: 12px;
					color: var(--el-text-color-secondary);
				}
				.personal-tags-empty {
					font-size: 12px;
					color: var(--el-text-color-placeholder);
				}
			}
		}
	}
	.personal-body {
		padding: 24px 32px 28px;
		.personal-section-title {
			position: relative;
			padding-left: 10px;
			margin-bottom: 22px;
			font-size: 14px;
			font-weight: 600;
			color: var(--el-text-color-regular);
			&::after {
				content: '';
				width: 3px;
				height: 12px;
				border-radius: 2px;
				position: absolute;
				left: 0;
				top: 50%;
				transform: translateY(-50%);
				background: var(--el-color-primary);
			}
		}
		.personal-form {
			max-width: 760px;
			.el-form-item {
				margin-bottom: 22px;
			}
		}
		.personal-actions {
			display: flex;
			align-items: center;
		}
	}
	.personal-safe {
		.personal-safe-item {
			display: flex;
			align-items: center;
			gap: 16px;
			padding: 16px 0;
			border-bottom: 1px solid var(--el-border-color-lighter);
			&:first-of-type {
				padding-top: 0;
			}
			&:last-of-type {
				padding-bottom: 0;
				border-bottom: none;
			}
			.personal-safe-icon {
				flex-shrink: 0;
				width: 40px;
				height: 40px;
				display: flex;
				align-items: center;
				justify-content: center;
				border-radius: 10px;
				font-size: 18px;
				&.is-primary {
					color: var(--el-color-primary);
					background: var(--el-color-primary-light-9);
				}
				&.is-success {
					color: var(--el-color-success);
					background: var(--el-color-success-light-9);
				}
				&.is-warning {
					color: var(--el-color-warning);
					background: var(--el-color-warning-light-9);
				}
			}
			.personal-safe-info {
				flex: 1;
				min-width: 0;
				.personal-safe-label {
					font-size: 14px;
					font-weight: 500;
					color: var(--el-text-color-regular);
					margin-bottom: 4px;
				}
				.personal-safe-value {
					font-size: 13px;
					color: var(--el-text-color-secondary);
					@include text-ellipsis(1);
				}
			}
		}
	}
}

/* 窄屏下头部改为纵向居中排列 */
@media screen and (max-width: 768px) {
	.personal {
		.personal-banner {
			flex-direction: column;
			text-align: center;
			gap: 8px;
			padding: 24px 16px;
			.personal-meta .personal-tags {
				justify-content: center;
			}
		}
		.personal-body {
			padding: 20px 16px 24px;
		}
	}
}
</style>

<style lang="scss">
/* 密码修改弹窗样式 */
.pwd-dialog {
	border-radius: 12px;
	.el-dialog__header {
		padding: 20px 24px 8px;
		margin-right: 0;
	}
	.el-dialog__body {
		padding: 12px 24px 0;
	}
	.el-dialog__footer {
		padding: 8px 24px 20px;
	}
	.pwd-header {
		display: flex;
		align-items: center;
		gap: 12px;
		.pwd-header-icon {
			flex-shrink: 0;
			width: 40px;
			height: 40px;
			border-radius: 10px;
			display: flex;
			align-items: center;
			justify-content: center;
			background: var(--el-color-primary-light-9);
			color: var(--el-color-primary);
		}
		.pwd-header-title {
			font-size: 16px;
			font-weight: 600;
			color: var(--el-text-color-primary);
		}
		.pwd-header-sub {
			margin-top: 2px;
			font-size: 12px;
			color: var(--el-text-color-secondary);
		}
	}
	.pwd-form {
		.el-form-item {
			margin-bottom: 18px;
		}
		.el-form-item__label {
			font-weight: 500;
			color: var(--el-text-color-regular);
			padding-bottom: 4px;
		}
	}
	.pwd-strength {
		width: 100%;
		display: flex;
		align-items: center;
		gap: 10px;
		margin-top: 8px;
		.pwd-strength-bars {
			flex: 1;
			display: flex;
			gap: 6px;
		}
		.pwd-strength-bar {
			flex: 1;
			height: 4px;
			border-radius: 2px;
			background: var(--el-fill-color);
			transition: background-color 0.2s ease;
			&.is-active.is-weak {
				background: var(--el-color-danger);
			}
			&.is-active.is-medium {
				background: var(--el-color-warning);
			}
			&.is-active.is-strong {
				background: var(--el-color-success);
			}
		}
		.pwd-strength-text {
			font-size: 12px;
			&.is-weak {
				color: var(--el-color-danger);
			}
			&.is-medium {
				color: var(--el-color-warning);
			}
			&.is-strong {
				color: var(--el-color-success);
			}
		}
	}
}

/* 窄屏适配：弹窗不超出视口 */
@media screen and (max-width: 500px) {
	.pwd-dialog {
		width: calc(100vw - 24px) !important;
	}
}
</style>
