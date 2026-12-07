<template>
	<div class="user-info-head" @click="editCropper()">
		<el-avatar :size="100" :src="options.img" />
		<div class="user-info-head-mask">
			<el-icon :size="18"><ele-Camera /></el-icon>
			<span>更换头像</span>
		</div>
		<el-dialog
			v-model="dialogVisiable"
			width="560px"
			append-to-body
			:close-on-click-modal="false"
			class="avatar-cropper-dialog"
			@opened="modalOpened"
			@close="closeDialog"
		>
			<template #header>
				<div class="acd-header">
					<div class="acd-header-icon">
						<el-icon :size="18"><ele-Camera /></el-icon>
					</div>
					<div>
						<div class="acd-header-title">更换头像</div>
						<div class="acd-header-sub">选择图片后拖动裁剪框，调整到满意的效果</div>
					</div>
				</div>
			</template>
			<div class="acd-stage">
				<vue-cropper
					ref="cropper"
					:img="options.img"
					:info="true"
					:autoCrop="options.autoCrop"
					:autoCropWidth="options.autoCropWidth"
					:autoCropHeight="options.autoCropHeight"
					:fixedBox="options.fixedBox"
					:outputType="options.outputType"
					:centerBox="true"
					v-if="visible"
					class="cropper"
				/>
			</div>
			<div class="acd-toolbar">
				<el-upload action="#" :http-request="requestUpload" :show-file-list="false" :before-upload="beforeUpload" accept="image/*">
					<el-button plain>
						<el-icon class="el-icon--left"><ele-Upload /></el-icon>
						选择图片
					</el-button>
				</el-upload>
				<div class="acd-toolbar-rotate">
					<el-tooltip content="向左旋转" placement="top">
						<el-button plain circle @click="rotateLeft()">
							<el-icon><ele-RefreshLeft /></el-icon>
						</el-button>
					</el-tooltip>
					<el-tooltip content="向右旋转" placement="top">
						<el-button plain circle @click="rotateRight()">
							<el-icon><ele-RefreshRight /></el-icon>
						</el-button>
					</el-tooltip>
				</div>
			</div>
			<template #footer>
				<el-button @click="dialogVisiable = false">取消</el-button>
				<el-button type="primary" @click="uploadImg()">
					<el-icon class="el-icon--left"><ele-Check /></el-icon>
					保存头像
				</el-button>
			</template>
		</el-dialog>
	</div>
</template>

<script setup>
import 'vue-cropper/dist/index.css';
import { VueCropper } from 'vue-cropper';
import { useUserInfo } from '/@/stores/userInfo';
import { getCurrentInstance, nextTick, reactive, ref, computed, onMounted } from 'vue';
import { base64ToFile } from '/@/utils/tools';
const userStore = useUserInfo();
const { proxy } = getCurrentInstance();

const open = ref(false);
const visible = ref(false);
const title = ref('修改头像');
const emit = defineEmits(['uploadImg']);
const props = defineProps({
	modelValue: {
		type: Boolean,
		default: false,
		required: true,
	},
});
const dialogVisiable = computed({
	get() {
		return props.modelValue;
	},
	set(newVal) {
		emit('update:modelValue', newVal);
	},
});

//图片裁剪数据
const options = reactive({
	img: userStore.userInfos.avatar, // 裁剪图片的地址
	fileName: '',
	autoCrop: true, // 是否默认生成截图框
	autoCropWidth: 200, // 默认生成截图框宽度
	autoCropHeight: 200, // 默认生成截图框高度
	fixedBox: true, // 固定截图框大小 不允许改变
	outputType: 'png', // 默认生成截图为PNG格式
});

/** 编辑头像 */
function editCropper() {
	dialogVisiable.value = true;
}
/** 打开弹出层结束时的回调 */
function modalOpened() {
	nextTick(() => {
		visible.value = true;
	});
}
/** 覆盖默认上传行为 */
function requestUpload() {}
/** 向左旋转 */
function rotateLeft() {
	proxy.$refs.cropper.rotateLeft();
}
/** 向右旋转 */
function rotateRight() {
	proxy.$refs.cropper.rotateRight();
}
/** 图片缩放 */
function changeScale(num) {
	num = num || 1;
	proxy.$refs.cropper.changeScale(num);
}
/** 上传预处理 */
function beforeUpload(file) {
	if (file.type.indexOf('image/') == -1) {
		proxy.$modal.msgError('文件格式错误，请上传图片类型,如：JPG，PNG后缀的文件。');
	} else {
		const reader = new FileReader();
		reader.readAsDataURL(file);
		reader.onload = () => {
			options.img = reader.result;
			options.fileName = file.name;
		};
	}
}
/** 上传图片 */
function uploadImg() {
	// 获取截图的 base64 数据
	proxy.$refs.cropper.getCropData((data) => {
		let img = new Image();
		img.src = data;
		img.onload = async () => {
			let _data = compress(img);
			const imgFile = base64ToFile(_data, options.fileName);
			emit('uploadImg', imgFile);
		};
	});
}
// 压缩图片
function compress(img) {
	let canvas = document.createElement('canvas');
	let ctx = canvas.getContext('2d');
	// let initSize = img.src.length;
	let width = img.width;
	let height = img.height;
	canvas.width = width;
	canvas.height = height;
	// 铺底色
	ctx.fillStyle = '#fff';
	ctx.fillRect(0, 0, canvas.width, canvas.height);
	ctx.drawImage(img, 0, 0, width, height);
	// 进行压缩
	let ndata = canvas.toDataURL('image/jpeg', 0.8);
	return ndata;
}

/** 关闭窗口 */
function closeDialog() {
	visible.value = false;
	options.img = userStore.userInfos.avatar;
}

const updateAvatar = (img) => {
	options.img = img;
};

defineExpose({
	updateAvatar,
});
</script>

<style lang="scss" scoped>
.user-info-head {
	position: relative;
	display: inline-block;
	width: 100px;
	height: 100px;
	border-radius: 50%;
	cursor: pointer;
}

.user-info-head-mask {
	position: absolute;
	inset: 0;
	border-radius: 50%;
	background: rgba(0, 0, 0, 0.45);
	color: #fff;
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	gap: 4px;
	font-size: 12px;
	opacity: 0;
	transition: opacity 0.2s ease;
	pointer-events: none;
}

.user-info-head:hover .user-info-head-mask {
	opacity: 1;
}
</style>

<style lang="scss">
/* 弹窗 append-to-body，scoped 样式不生效，故单独全局块 */
.avatar-cropper-dialog {
	border-radius: 12px;
	.el-dialog__header {
		padding: 20px 24px 12px;
		margin-right: 0;
	}
	.el-dialog__body {
		padding: 8px 24px 4px;
	}
	.el-dialog__footer {
		padding: 12px 24px 20px;
	}
	.acd-header {
		display: flex;
		align-items: center;
		gap: 12px;
		.acd-header-icon {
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
		.acd-header-title {
			font-size: 16px;
			font-weight: 600;
			color: var(--el-text-color-primary);
		}
		.acd-header-sub {
			margin-top: 2px;
			font-size: 12px;
			color: var(--el-text-color-secondary);
		}
	}
	.acd-stage {
		display: flex;
		justify-content: center;
		padding: 12px;
		background: var(--el-fill-color-light);
		border: 1px solid var(--el-border-color-lighter);
		border-radius: 10px;
	}
	.cropper {
		width: 100%;
		max-width: 460px;
		height: 360px;
		border-radius: 6px;
	}
	.acd-toolbar {
		display: flex;
		align-items: center;
		justify-content: space-between;
		margin-top: 14px;
		.acd-toolbar-rotate {
			display: flex;
			gap: 8px;
		}
	}
}

/* 窄屏适配：弹窗不超出视口 */
@media screen and (max-width: 600px) {
	.avatar-cropper-dialog {
		width: calc(100vw - 24px) !important;
		.cropper {
			height: 300px;
		}
	}
}
</style>
