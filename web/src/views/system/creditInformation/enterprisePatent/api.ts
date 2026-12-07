import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';
export const apiPrefix = 'api/credit/patents/';
import { Session } from '/@/utils/storage';
/***
 * 上传文件
 * @param data
 */
export function AddObj(data: AddReq,id:any) {
	return request({
		url: apiPrefix,
		method: 'post',
		data: data
	});
}
export function GetObj(id:any,query:PageQuery) {
	return request({
		url: apiPrefix,
		method: 'get',
		params: {'library':id,...query},
	});
}
export function Rename(query: PageQuery,id:any) {
	return request({
		url: apiPrefix + id + '/',
		method: 'put',
		data: query,
	});
}

export function DelObj(id: DelReq) {
	return request({
		method: 'delete',
		url: apiPrefix +id + '/'
	});
}
export function DelFile(id: DelReq) {
	return request({
		url: '/api/system/file/' +id + '/',
		method: 'delete'
	});
}
