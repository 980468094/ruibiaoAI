import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = 'api/credit/libraries/';

export function GetList(query: PageQuery) {
	return request({
		url: apiPrefix,
		method: 'get',
		params: query,
	});
}
export function Rename(id: InfoReq,query: PageQuery) {
	return request({
		url: apiPrefix + id + '/',
		method: 'patch',
		data: query,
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


export function DelObj(id: DelReq) {
	return request({
		url: apiPrefix +id + '/',
		method: 'delete',
		data: { id },
	});
}

/**
 * 根据资信库ID自动查询企业工商信息并填充
 * @param libraryId 资信库ID
 * @param companyName 企业名称（可选，不传则使用资信库name）
 */
export function AutoFillCompanyInfo(libraryId: number | string, companyName?: string) {
	return request({
		url: apiPrefix + libraryId + '/auto_fill_company_info/',
		method: 'post',
		data: { company_name: companyName || '' },
		timeout: 60000,
	});
}
