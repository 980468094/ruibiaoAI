import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';
export const apiPrefix = 'api/credit/qualifications/';
export const apiPrefixnolibraries = 'api/credit/';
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
		url: apiPrefix + id + '/',
	});
}

/***
 * 资质证书OCR识别（超时120秒）
 * @param fileId 文件ID
 */
export function OcrQualification(fileId: string | number) {
	return request({
		url: apiPrefix + 'ocr/',
		method: 'post',
		data: { file_id: fileId },
		timeout: 120000
	});
}
