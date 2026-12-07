import { request } from '/@/utils/service';
import { UserPageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = '/api/task_bid/';
export function GetList(query: UserPageQuery) {
	return request({
		url: apiPrefix,
		method: 'get',
		params: query,
	});
}
export function AddObj(obj: AddReq) {
	return request({
		url: apiPrefix,
		method: 'post',
		data: obj,
	});
}
export function updatOneObj(obj: AddReq) {
	return request({
		url: apiPrefix + `${obj.id}/`,
		method: 'put',
		data: obj,
	});
}
export function AddObjThtree(obj: AddReq, config?: any) {
	return request({
		url: '/api/writecataloguestr/',
		method: 'post',
		data: obj,
		...config,
	});
}
export function delObjThtree(obj: AddReq) {
	return request({
		url: `/api/writecataloguefull1/${obj}/`,
		method: 'delete',
	});
}
export function UpdateObj(obj: EditReq) {
	return request({
		url: apiPrefix + obj.id + '/',
		method: 'put',
		data: obj,
	});
}
// 第四步修改章节
export function UpdateObjZj(obj: EditReq) {
	return request({
		url: '/api/writecataloguefull1/' + obj.id + '/',
		method: 'put',
		data: obj,
	});
}
export function Updatecontent(obj: EditReq) {
	return request({
		url: '/api/writecontentf/save_content/',
		method: 'put',
		data: obj,
	});
}

export function getcatainfo(id: any) {
	return request({
		url: '/api/getcatainfo/',
		method: 'get',
		params: { task_id: id },
	});
}
export function DelObj(id: DelReq) {
	return request({
		url: apiPrefix + id + '/',
		method: 'delete',
		data: { id },
	});
}

export function GetListQyzsk() {
	return request({
		url: 'api/knowledge/knowledgebase/?page=1&limit=99999',
		method: 'get',
		params: { kb_type: 'enterprise' },
	});
}
export function GetListGrzsk() {
	return request({
		url: 'api/knowledge/knowledgebase/?page=1&limit=99999',
		method: 'get',
		params: { kb_type: 'personal' },
	});
}
export function GetListTk() {
	return request({
		url: 'api/gallery/galleries/?page=1&limit=99999',
		method: 'get',
	});
}
// 图库图片检索（方案B：占位符 + 人工检索插入正文）
// gallery_ids: 任务关联图库 ID 数组；keyword: 可选，按 标题/描述 模糊匹配
export function getGallerySearch(params: { gallery_ids: number[] | string; keyword?: string }) {
	return request({
		url: 'api/gallery/search/',
		method: 'get',
		params,
	});
}

export function GetListZxk() {
	return request({
		url: 'api/credit/libraries/?page=1&limit=99999',
		method: 'get',
	});
}
export function DelObjFile(id: DelReq) {
	return request({
		url: '/api/system/file/' + id + '/',
		method: 'delete',
		data: { id },
	});
}
///writecontentone/

//
export function GetOTwoData(id: InfoReq) {
	return request({
		url: `/api/taskbidanaly/?task=${id}`,
		method: 'get',
	});
}

// 第三步回显：读取任务已生成的目录思路与目录（TaskCatalogueSummary.results + TaskCatalogueStr）。
// 有数据直接回显，不再触发 writecatalogue 的"先删后生成"链路。
export function getCatalogueSaved(task_id: InfoReq) {
	return request({
		url: '/api/catalogue_saved/',
		method: 'get',
		params: { task_id },
	});
}

export function GetOneData(id: InfoReq) {
	return request({
		url: apiPrefix + `?id=${id}`,
		method: 'get',
	});
}

export function GetFourData(id: InfoReq) {
	return request({
		url: `/api/writecontentf/?task=${id}`,
		method: 'get',
	});
}
// /writecontentf/get_catalogue_content/
export function GetCatalogue(id: InfoReq) {
	return request({
		url: `/api/writecontentf/get_catalogue_content/?id=${id}`,
		method: 'get',
	});
}
export function checkIdentity(id: InfoReq) {
	return request({
		url: `/api/credit/staff/check_identity/?library_id=${id}`,
		method: 'get',
	});
}
// 目录模式：商务模板复用 + 目录树编辑
export function insertTemplate(obj: AddReq) {
	return request({
		url: `/api/credit/business_template/${obj.template_id}/insert_to_catalog/`,
		method: 'post',
		data: obj,
	});
}
export function reorderTree(obj: any) {
	return request({
		url: '/api/writecataloguefull1/reorder/',
		method: 'post',
		data: obj,
	});
}
export function addCatalogueNode(obj: AddReq) {
	return request({
		url: '/api/writecataloguefull1/add_node/',
		method: 'post',
		data: obj,
	});
}
export function getBusinessTemplates(params: any) {
	return request({
		url: '/api/credit/business_template/',
		method: 'get',
		params,
	});
}
