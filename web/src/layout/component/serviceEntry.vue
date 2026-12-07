<template>
	<!-- 全局客服入口：右下角常驻，任何页面（含未登录）都能扫码加客服微信咨询问题 -->
	<div class="layout-service-entry">
		<el-popover placement="left" :width="230" trigger="hover" :show-arrow="false" popper-class="layout-service-entry-popper">
			<template #reference>
				<div class="layout-service-entry-btn">
					<el-icon><ele-Headset /></el-icon>
					<span>客服</span>
				</div>
			</template>
			<div class="layout-service-entry-card">
				<img :src="serviceQrcode" alt="客服企业微信二维码" />
				<div class="title">微信扫一扫，添加客服微信</div>
				<div class="desc">使用中遇到问题，随时找我咨询</div>
			</div>
		</el-popover>
	</div>
</template>

<script setup lang="ts" name="serviceEntry">
import serviceQrcode from '/@/assets/img/service-qrcode.jpg';
</script>

<style scoped lang="scss">
.layout-service-entry {
	position: fixed;
	right: 16px;
	bottom: 88px;
	z-index: 1900;
	.layout-service-entry-btn {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		width: 48px;
		height: 48px;
		border-radius: 50%;
		background: var(--el-color-primary);
		color: #fff;
		font-size: 12px;
		line-height: 1.2;
		cursor: pointer;
		box-shadow: 0 2px 12px 0 rgba(0, 0, 0, 0.15);
		transition: transform 0.2s;
		.el-icon {
			font-size: 18px;
			margin-bottom: 2px;
		}
		&:hover {
			transform: translateY(-2px);
		}
	}
}
.layout-service-entry-card {
	display: flex;
	flex-direction: column;
	align-items: center;
	padding: 4px 0;
	img {
		width: 180px;
		height: 180px;
		object-fit: contain;
	}
	.title {
		margin-top: 8px;
		font-size: 13px;
		color: var(--el-text-color-primary);
	}
	.desc {
		margin-top: 2px;
		font-size: 12px;
		color: var(--el-text-color-secondary);
		text-align: center;
	}
}

/* 移动端按钮缩小并上移，避免遮挡底部操作区 */
@media screen and (max-width: 1000px) {
	.layout-service-entry {
		right: 10px;
		bottom: 70px;
		.layout-service-entry-btn {
			width: 42px;
			height: 42px;
		}
	}
}
</style>
