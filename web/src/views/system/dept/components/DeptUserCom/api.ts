import { request, downloadFile } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

type GetListType = PageQuery & { show_all: string };

export const apiPrefix = '/api/system/user/';

/**
 * role 是多对多字段，后端只接受数组。
 * 原来无条件 `obj.role = [obj.role]`，在角色改为多选后会变成 [[id]] 导致提交失败。
 */
function normalizeRole(obj: any) {
	if (obj.role === undefined || obj.role === null || obj.role === '') {
		obj.role = [];
	} else if (!Array.isArray(obj.role)) {
		obj.role = [obj.role];
	}
	return obj;
}


export function GetList(query: GetListType) {
	return request({
		url: apiPrefix,
		method: 'get',
		params: query,
	});
}
export function GetObj(id: InfoReq) {
	return request({
		url: apiPrefix + id,
		method: 'get',
	});
}

export function AddObj(obj: AddReq) {
	// 转换为字符串
	normalizeRole(obj);
	return request({
		url: apiPrefix,
		method: 'post',
		data: obj,
	});
}

export function UpdateObj(obj: EditReq) {
	normalizeRole(obj);
	return request({
		url: apiPrefix + obj.id + '/',
		method: 'put',
		data: obj,
	});
}

export function DelObj(id: DelReq) {
	return request({
		url: apiPrefix + id + '/',
		method: 'delete',
		data: { id },
	});
}

export function exportData(params: any) {
	return downloadFile({
		url: apiPrefix + 'export_data/',
		params: params,
		method: 'get',
	});
}

export function getDeptInfoById(id: string, type: string) {
	return request({
		url: `/api/system/dept/dept_info/?dept_id=${id}&show_all=${type}`,
		method: 'get',
	});
}

export function resetPwd(id: number, data: { [key: string]: string }) {
	return request({
		url: `/api/system/user/${id}/reset_password/`,
		method: 'put',
		data,
	});
}
