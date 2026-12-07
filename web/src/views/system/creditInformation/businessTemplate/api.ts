import { request } from '/@/utils/service';
import { PageQuery, AddReq, DelReq, EditReq, InfoReq } from '@fast-crud/fast-crud';

export const apiPrefix = '/api/credit/business_template/';

export function GetList(query: PageQuery) {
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
	return request({
		url: apiPrefix,
		method: 'post',
		data: obj,
	});
}

export function UpdateObj(obj: EditReq) {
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

/**
 * 解析模板文件，提取名称和描述
 * @param fileId 已上传到 FileList 的文件ID
 */
export function ParseTemplate(fileId: string | number) {
	return request({
		url: apiPrefix + 'parse_template/',
		method: 'post',
		data: { file_id: fileId },
		// 后端同步执行 docx→HTML 转换 + 两次 LLM 调用(占位符泛化 + 名称/描述提取)，
		// 大文件常超全局 20s 默认超时，与 scan/extract 一致放到 10 分钟
		timeout: 600000,
	});
}

/**
 * 扫描标书章节，识别可复用模板候选
 */
export function ScanTemplates(fileId: string | number) {
	return request({
		url: apiPrefix + 'scan_templates/',
		method: 'post',
		data: { file_id: fileId },
		// 大文件需切分 + LLM 逐章节分类，耗时远超全局 20s 默认超时
		timeout: 600000,
	});
}

/**
 * 对选中的章节做去歧义提取 + 当前库查重
 */
export function ExtractTemplates(fileId: string | number, indexes: number[], library: string | number) {
	return request({
		url: apiPrefix + 'extract_templates/',
		method: 'post',
		data: { file_id: fileId, indexes, library },
		// 多章节 LLM 提取同样耗时较长，避免默认 20s 超时
		timeout: 600000,
	});
}

/**
 * 批量保存提取结果
 */
export function SaveExtracted(fileId: string | number, library: string | number, items: any[]) {
	return request({
		url: apiPrefix + 'save_extracted/',
		method: 'post',
		data: { file_id: fileId, library, items },
	});
}
