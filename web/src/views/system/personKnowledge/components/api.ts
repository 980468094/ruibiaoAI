import Header from '/@/layout/component/header.vue';
import { request } from '/@/utils/service';
import { UserPageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = '/api/knowledge/documents/';
export function GetList(query: UserPageQuery,id:any) {
	return request({
		url: apiPrefix,
		method: 'get',
		params: {
			...query,
			kb: id,
		},
	});
}
export function GetObj(id: InfoReq) {
	return request({
		url: apiPrefix + id,
		method: 'get',
	});
}
export function AddObj(obj: AddReq) {
	return request({
		url: apiPrefix,
		method: 'post',
		data: obj,
	});
}

export function UpdateObj(id:any, obj: EditReq) {
	return request({
		url:  'api/knowledge/' + id + '/documents',
		method: 'post',
		headers:{
			'Content-Type':'multipart/form-data'
		},
		data: obj,
	});
}

export function DelObj(id: any, doc_id: any) {
	return request({
		url: apiPrefix + doc_id + '/',
		method: 'delete'
	});
}

// 添加重新解析文件的API函数
export function ReparseFile(id: any, doc_id: any) {
	return request({
		url: apiPrefix  + 'reparse/?id=' + doc_id,
		method: 'get'
	});
}