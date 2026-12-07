import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';
export const apiPrefix = '/api/credit/company_info/';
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
export function GetObj(id:any) {
	return request({
		url: apiPrefix,
		method: 'get',
		params:{
			library: id,
			page: 1,
			limit: 20
		}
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
		url: apiPrefix + id + '/',
		method: 'delete'
	});
}

export function DelFile(id: DelReq) {
	return request({
		url: '/api/system/file/' +id + '/',
		method: 'delete'
	});
}

/***
 * 营业执照OCR识别（超时120秒，因涉及OCR+LLM处理）
 * @param fileId 文件ID
 */
export function OcrBusinessLicense(fileId: string | number) {
	return request({
		url: apiPrefix + 'ocr/',
		method: 'post',
		data: { file_id: fileId },
		timeout: 120000
	});
}
