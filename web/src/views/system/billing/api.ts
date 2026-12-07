import { request } from '/@/utils/service';

/** 上架商品 */
export function getProducts() {
	return request({
		url: '/api/billing/products/',
		method: 'get',
	});
}

/** 当前用户额度摘要 */
export function getQuota() {
	return request({
		url: '/api/billing/quota/',
		method: 'get',
	});
}

/** 创建订单（价格、次数由服务端计算） */
export function createOrder(data: object) {
	return request({
		url: '/api/billing/orders/',
		method: 'post',
		data,
	});
}

/** 订单详情 */
export function getOrder(orderNo: string) {
	return request({
		url: `/api/billing/orders/${orderNo}/`,
		method: 'get',
	});
}

/** 主动查单（回调延迟时补偿） */
export function syncOrder(orderNo: string) {
	return request({
		url: `/api/billing/orders/${orderNo}/sync/`,
		method: 'post',
	});
}

/** 本人订单列表 */
export function getOrders(params: object) {
	return request({
		url: '/api/billing/orders/',
		method: 'get',
		params,
	});
}

/** 本人额度流水 */
export function getTransactions(params: object) {
	return request({
		url: '/api/billing/transactions/',
		method: 'get',
		params,
	});
}
