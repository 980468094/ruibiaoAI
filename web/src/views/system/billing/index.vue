<template>
	<div class="billing-page">
		<div class="billing-header">
			<div class="billing-header__title">
				<span>会员中心</span>
				<el-tag v-if="!enabled" type="info" size="small">付费功能未开启</el-tag>
			</div>
			<div class="billing-header__quota">
				<div class="quota-block">
					<div class="quota-block__label">剩余生成次数</div>
					<div class="quota-block__value">{{ quota.total_remaining ?? 0 }}</div>
				</div>
				<div class="quota-block">
					<div class="quota-block__label">会员到期时间</div>
					<div class="quota-block__value quota-block__value--small">
						{{ quota.member_expire_time || '未开通' }}
					</div>
				</div>
				<el-button :loading="loading" @click="loadAll">刷新</el-button>
			</div>
		</div>

		<el-alert
			v-if="quota.is_superuser"
			type="info"
			:closable="false"
			show-icon
			title="超级管理员不消耗生成次数"
			class="billing-alert"
		/>

		<div class="billing-section">
			<div class="billing-section__title">主套餐</div>
			<div class="product-grid">
				<div
					v-for="item in mainProducts"
					:key="item.code"
					class="product-card"
					:class="{ 'product-card--disabled': !enabled }"
				>
					<div class="product-card__name">{{ item.name }}</div>
					<div class="product-card__price">
						<span class="price-symbol">¥</span>{{ item.price }}
					</div>
					<div class="product-card__meta">
						<span>{{ item.quota }} 次</span>
						<span>有效期 {{ item.valid_days }} 天</span>
					</div>
					<el-button type="primary" :disabled="!enabled" :loading="ordering === item.code" @click="buy(item)">
						立即购买
					</el-button>
				</div>
			</div>
		</div>

		<div class="billing-section">
			<div class="billing-section__title">
				加油包
				<span class="billing-section__tip" v-if="!quota.can_buy_addon">需先购买主套餐</span>
			</div>
			<div class="product-grid">
				<div
					v-for="item in addonProducts"
					:key="item.code"
					class="product-card"
					:class="{ 'product-card--disabled': !enabled || !quota.can_buy_addon }"
				>
					<div class="product-card__name">{{ item.name }}</div>
					<div class="product-card__price">
						<span class="price-symbol">¥</span>{{ item.price }}
					</div>
					<div class="product-card__meta">
						<span>{{ item.quota }} 次</span>
						<span>随会员到期</span>
					</div>
					<el-button
						type="primary"
						:disabled="!enabled || !quota.can_buy_addon"
						:loading="ordering === item.code"
						@click="buy(item)"
					>
						立即购买
					</el-button>
				</div>
			</div>
		</div>

		<div class="billing-section">
			<el-tabs v-model="activeTab">
				<el-tab-pane label="我的订单" name="orders">
					<el-table :data="orders" size="small" v-loading="loading">
						<el-table-column prop="order_no" label="订单号" min-width="170" />
						<el-table-column prop="product_name" label="商品" min-width="120" />
						<el-table-column prop="total_amount" label="金额(元)" width="100" />
						<el-table-column prop="status_display" label="状态" width="90" />
						<el-table-column prop="create_datetime" label="下单时间" min-width="160" />
					</el-table>
				</el-tab-pane>
				<el-tab-pane label="额度流水" name="transactions">
					<el-table :data="transactions" size="small" v-loading="loading">
						<el-table-column prop="transaction_type_display" label="类型" width="100" />
						<el-table-column prop="change_quota" label="变化" width="80" />
						<el-table-column prop="balance_after" label="批次剩余" width="90" />
						<el-table-column prop="remark" label="说明" min-width="180" />
						<el-table-column prop="create_datetime" label="时间" min-width="160" />
					</el-table>
				</el-tab-pane>
			</el-tabs>
		</div>

		<el-dialog v-model="payDialog.visible" title="支付宝扫码支付" width="380px" :close-on-click-modal="false" @closed="stopPolling">
			<div class="pay-dialog">
				<div class="pay-dialog__amount">¥ {{ payDialog.amount }}</div>
				<div class="pay-dialog__product">{{ payDialog.productName }}</div>
				<img v-if="payDialog.qrDataUrl" :src="payDialog.qrDataUrl" class="pay-dialog__qr" alt="支付宝二维码" />
				<div class="pay-dialog__tip">
					<span v-if="payDialog.status === 'pending'">请使用支付宝扫码支付，剩余 {{ payDialog.countdown }} 秒</span>
					<span v-else-if="payDialog.status === 'paid'">支付成功，正在刷新额度…</span>
					<span v-else>订单已关闭，请重新下单</span>
				</div>
			</div>
		</el-dialog>
	</div>
</template>

<script setup lang="ts" name="billingCenter">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import QRCode from 'qrcode';
import * as billingApi from './api';

interface Product {
	code: string;
	name: string;
	product_type: 'main' | 'addon';
	price: string;
	quota: number;
	valid_days: number;
}

const loading = ref(false);
const ordering = ref('');
const enabled = ref(false);
const products = ref<Product[]>([]);
const quota = reactive<any>({ total_remaining: 0, member_expire_time: null, can_buy_addon: false, is_superuser: false });
const orders = ref<any[]>([]);
const transactions = ref<any[]>([]);
const activeTab = ref('orders');

const payDialog = reactive({
	visible: false,
	orderNo: '',
	amount: '0.00',
	productName: '',
	qrDataUrl: '',
	status: 'pending',
	countdown: 0,
});

let pollTimer: any = null;
let countdownTimer: any = null;

// 计费接口用 HTTP 状态码（400/402/403/404）表态，axios 会 reject，需要从响应体取 msg
const pickError = (err: any, fallback: string) => {
	return err?.response?.data?.msg || err?.msg || fallback;
};

const mainProducts = computed(() => products.value.filter((item) => item.product_type === 'main'));
const addonProducts = computed(() => products.value.filter((item) => item.product_type === 'addon'));

const loadQuota = async () => {
	const res: any = await billingApi.getQuota();
	if (res.code === 2000) {
		Object.assign(quota, res.data);
		enabled.value = !!res.data.billing_enabled;
	}
};

const loadProducts = async () => {
	const res: any = await billingApi.getProducts();
	if (res.code === 2000) products.value = res.data || [];
};

const loadOrders = async () => {
	const res: any = await billingApi.getOrders({ page: 1, limit: 20 });
	if (res.code === 2000) orders.value = res.data?.results || [];
};

const loadTransactions = async () => {
	const res: any = await billingApi.getTransactions({ page: 1, limit: 20 });
	if (res.code === 2000) transactions.value = res.data?.results || [];
};

const loadAll = async () => {
	loading.value = true;
	try {
		await Promise.all([loadQuota(), loadProducts(), loadOrders(), loadTransactions()]);
	} finally {
		loading.value = false;
	}
};

const stopPolling = () => {
	if (pollTimer) clearInterval(pollTimer);
	if (countdownTimer) clearInterval(countdownTimer);
	pollTimer = null;
	countdownTimer = null;
};

const refreshOrder = async () => {
	if (!payDialog.orderNo) return;
	try {
		const res: any = await billingApi.getOrder(payDialog.orderNo);
		if (res.code !== 2000) return;
		payDialog.status = res.data.status;
		payDialog.countdown = res.data.remaining_seconds;
		if (res.data.status === 'paid') {
			stopPolling();
			ElMessage.success('支付成功，额度已到账');
			setTimeout(async () => {
				payDialog.visible = false;
				await loadAll();
			}, 800);
		} else if (res.data.status === 'closed') {
			stopPolling();
		}
	} catch (err) {
		// 轮询失败不打断用户，下一次继续
	}
};

const buy = async (product: Product) => {
	if (!enabled.value) {
		ElMessage.warning('付费功能未开启');
		return;
	}
	ordering.value = product.code;
	try {
		const res: any = await billingApi.createOrder({
			product_code: product.code,
			quantity: 1,
			idempotency_key: `${product.code}-${Date.now()}`,
		});
		if (res.code !== 2000) return;
		const order = res.data;
		payDialog.visible = true;
		payDialog.orderNo = order.order_no;
		payDialog.amount = order.total_amount;
		payDialog.productName = order.product_name;
		payDialog.status = order.status;
		payDialog.countdown = order.remaining_seconds;
		payDialog.qrDataUrl = order.qr_code ? await QRCode.toDataURL(order.qr_code, { width: 240, margin: 1 }) : '';
		stopPolling();
		pollTimer = setInterval(refreshOrder, 2500);
		countdownTimer = setInterval(() => {
			if (payDialog.countdown > 0) payDialog.countdown -= 1;
		}, 1000);
	} catch (err) {
		ElMessage.error(pickError(err, '下单失败，请稍后重试'));
	} finally {
		ordering.value = '';
	}
};

onMounted(loadAll);
onUnmounted(stopPolling);
</script>

<style scoped lang="scss">
.billing-page {
	padding: 20px;
	background: #f5f7fb;
	min-height: 100%;

	.billing-header {
		background: #fff;
		border-radius: 12px;
		padding: 20px 24px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		flex-wrap: wrap;
		gap: 16px;

		&__title {
			font-size: 20px;
			font-weight: 600;
			display: flex;
			align-items: center;
			gap: 10px;
		}

		&__quota {
			display: flex;
			align-items: center;
			gap: 32px;
		}
	}

	.billing-alert {
		margin-top: 12px;
	}

	.quota-block {
		&__label {
			font-size: 13px;
			color: #8a94a6;
			margin-bottom: 4px;
		}
		&__value {
			font-size: 28px;
			font-weight: 700;
			color: #2b6cff;
			line-height: 1.1;

			&--small {
				font-size: 15px;
				font-weight: 500;
				color: #333;
				padding-top: 10px;
			}
		}
	}

	.billing-section {
		margin-top: 16px;
		background: #fff;
		border-radius: 12px;
		padding: 20px 24px;

		&__title {
			font-size: 16px;
			font-weight: 600;
			margin-bottom: 16px;
			display: flex;
			align-items: center;
			gap: 10px;
		}

		&__tip {
			font-size: 12px;
			font-weight: 400;
			color: #e6a23c;
		}
	}

	.product-grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
		gap: 16px;
	}

	.product-card {
		border: 1px solid #e4e9f2;
		border-radius: 12px;
		padding: 18px;
		display: flex;
		flex-direction: column;
		gap: 10px;
		transition: all 0.2s;

		&:hover {
			border-color: #2b6cff;
			box-shadow: 0 6px 18px rgba(43, 108, 255, 0.12);
		}

		&--disabled {
			opacity: 0.6;

			&:hover {
				border-color: #e4e9f2;
				box-shadow: none;
			}
		}

		&__name {
			font-size: 16px;
			font-weight: 600;
		}

		&__price {
			font-size: 28px;
			font-weight: 700;
			color: #2b6cff;

			.price-symbol {
				font-size: 16px;
				margin-right: 2px;
			}
		}

		&__meta {
			display: flex;
			justify-content: space-between;
			font-size: 13px;
			color: #8a94a6;
		}
	}

	.pay-dialog {
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 8px;

		&__amount {
			font-size: 28px;
			font-weight: 700;
			color: #2b6cff;
		}

		&__product {
			font-size: 14px;
			color: #59627a;
		}

		&__qr {
			width: 220px;
			height: 220px;
			margin: 8px 0;
		}

		&__tip {
			font-size: 13px;
			color: #8a94a6;
			text-align: center;
		}
	}
}
</style>
