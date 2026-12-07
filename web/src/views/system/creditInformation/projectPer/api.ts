import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';
import { Session } from '/@/utils/storage';
export const apiPrefix = 'api/credit/staff/';
/***
 * 上传文件
 * @param data
 */
/**
 * 表单上传接口
 * @param data FormData对象，包含表单数据和文件
 * @param id 项目ID
 */
export function AddObj(data: FormData, id: any) {
	return request({
		url: apiPrefix,
		method: 'post',
		data: data,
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

/**
 * 身份证正面 OCR 识别
 * @param fileId 文件ID
 */
export function ExtractIdCardInfo(fileId: string | number) {
	return request({
		url: apiPrefix + 'extract_id_card_info/',
		method: 'post',
		data: { file_id: fileId },
	});
}
