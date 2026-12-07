import axios from 'axios';
import { get } from 'lodash-es';
import { ElMessage, ElMessageBox } from 'element-plus';
import type { Action } from 'element-plus';

// @ts-ignore
import { errorLog, errorCreate } from './tools.ts';
// import { env } from "/src/utils/util.env";
// import { useUserStore } from "../store/modules/user";
import { Local, Session } from '/@/utils/storage';
import qs from 'qs';
import { getBaseURL } from './baseUrl';
import pinia from '/@/stores/index';
import { useLoginModal } from '/@/stores/loginModal';
/**
 * @description 创建请求实例
 */
function createService() {
	// 创建一个 axios 实例
	const service = axios.create({
		timeout: 20000,
		headers: {
			'Content-Type': 'application/json;charset=utf-8',
		},
		paramsSerializer: {
			serialize(params) {
				interface paramsObj {
					[key: string]: any;
				}
				let result: paramsObj = {};
				for (const [key, value] of Object.entries(params)) {
					if (value) {
						result[key] = value;
					}
					if (typeof value === 'boolean') {
						result[key] = value ? 'True' : 'False';
					}
				}
				return qs.stringify(result);
			},
		},
	});
	// 请求拦截
	service.interceptors.request.use(
		(config) => {
			// 从 Session 获取 token 并添加到请求头
			const token = Session.get('token');
			if (token) {
				config.headers.Authorization = 'JWT ' + token;
			}
			return config;
		},
		(error) => {
			// 发送失败
			return Promise.reject(error);
		}
	);
	// 响应拦截
	service.interceptors.response.use(
		(response) => {
			if (response.config.responseType === 'blob') {
				return response;
			}
			// dataAxios 是 axios 返回数据中的 data
			const dataAxios = response.data;
			// 这个状态码是和后端约定的
			const { code } = dataAxios;
			// swagger判断
			if (dataAxios.swagger != undefined) {
				return dataAxios;
			}
			// 根据 code 进行判断
			if (code === undefined) {
				// 如果没有 code 代表这不是项目后端开发的接口
				errorCreate(`非标准返回：${dataAxios}， ${response.config.url}`, false);
				return dataAxios;
			} else {
				// 匿名浏览时「未提供身份认证」（后端 NotAuthenticated → HTTP 200 + code 4000）是预期结果：
				// 引导登录而非弹红色错误（与匿名 401 一致）。公共页挂载已门控不拉鉴权数据，
				// 此分支仅在匿名操作需鉴权内容时触发；code 4000 也用于一般校验错误，故按 msg 精确识别。
				if (!Session.get('token') && code === 4000 && typeof dataAxios.msg === 'string' && dataAxios.msg.includes('身份认证信息未提供')) {
					useLoginModal(pinia).open();
					return Promise.reject(dataAxios);
				}
				// 有 code 代表这是一个后端接口 可以进行进一步的判断
				switch (code) {
					case 400:
						// Local.clear();
						// Session.clear();
						errorCreate(`${dataAxios.msg}: ${response.config.url}`);
						// window.location.reload();
						break;
					case 401: {
						// 区分「会话过期」与「匿名操作需鉴权内容」：
						// 有 token（会话过期）→ 整页重载到主页冷启动弹登录；
						// 无 token（匿名浏览时点了需鉴权的内容）→ 页内弹登录框，不打断浏览
						const hadToken = !!Session.get('token');
						Session.clear();
						if (hadToken) {
							window.location.href = import.meta.env.VITE_PUBLIC_PATH + '#/documentSet?login=1';
						} else {
							useLoginModal(pinia).open();
						}
						break;
					}
					case 2000:
						// @ts-ignore
						if (response.config.unpack === false) {
							//如果不需要解包
							return dataAxios;
						}
						return dataAxios;
					case 4000:
						errorCreate(`${dataAxios.msg}`);
						break;
					default:
						// 不是正确的 code
						errorCreate(`${dataAxios.msg}`);
						break;
				}
				return Promise.reject(dataAxios);
			}
		},
		(error) => {
			const status = get(error, 'response.status');
			switch (status) {
				case 400:
					error.message = '请求错误';
					break;
				case 401: {
					const hadToken = !!Session.get('token');
					Session.clear();
					if (hadToken) {
						error.message = '登录授权过期，请重新登录';
						ElMessageBox.alert(error.message, '提示', {
							confirmButtonText: 'OK',
							callback: (action: Action) => {
								window.location.href = import.meta.env.VITE_PUBLIC_PATH + '#/documentSet?login=1';
							},
						});
					} else {
						// 匿名浏览时操作需鉴权内容：页内弹登录框
						error.message = '请先登录';
						useLoginModal(pinia).open();
					}
					break;
				}
				case 403:
					error.message = '拒绝访问';
					break;
				case 404:
					error.message = `请求地址出错: ${error.response.config.url}`;
					break;
				case 408:
					error.message = '请求超时';
					break;
				case 500:
					error.message = '服务器内部错误';
					break;
				case 501:
					error.message = '服务未实现';
					break;
				case 502:
					error.message = '网络连接异常，请稍后再试';
					break;
				case 503:
					error.message = '服务不可用';
					break;
				case 504:
					error.message = '网络请求超时';
					break;
				case 505:
					error.message = 'HTTP版本不受支持';
					break;
				// 注释编号:framework-service141116:代码开始行
				// 功能说明:自定义一个错误代码999，主要是匹配后端导出资料时错误__str__ returned non-string (type int)的匹配
				case 599:
					error.message = "所有外键所对应的类型必须都返回str类型,检查model类配置的__str__(self)方法是否配置返回了str类型";
					break;
				// 注释编号:framework-service141116:代码结束行
				default:
					break;
			}
			errorLog(error);
			if (status === 401) {
				// const userStore = useUserStore();
				// userStore.logout();
			}
			return Promise.reject(error);
		}
	);
	return service;
}

/**
 * @description 创建请求方法
 * @param {Object} service axios 实例
 */
function createRequestFunction(service: any) {
	return function (config: any) {
		const token = Session.get('token');
		const configDefault = {
			headers: {
				'Content-Type': get(config, 'headers.Content-Type', 'application/json'),
				...(token ? { Authorization: 'JWT ' + token } : {}),
			},
			baseURL: getBaseURL(),
			data: {},
		};

		// 深度合并 headers，确保 Authorization 不被覆盖
		const mergedConfig = Object.assign({}, configDefault, config);
		mergedConfig.headers = Object.assign({}, configDefault.headers, config?.headers);

		return service(mergedConfig);
	};
}

// 用于真实网络请求的实例和请求方法
export const service = createService();
export const request = createRequestFunction(service);

// 用于模拟网络请求的实例和请求方法
export const serviceForMock = createService();
export const requestForMock = createRequestFunction(serviceForMock);

/**
 * 下载文件
 * @param url
 * @param params
 * @param method
 * @param filename
 */
export const downloadFile = function ({ url, params, method, filename = '文件导出' }: any) {
	request({
		url: url,
		method: method,
		params: params,
		responseType: 'blob'
		// headers: {Accept: 'application/vnd.openxmlformats-officedocument'}
	}).then((res: any) => {
		const xlsxName = window.decodeURI(res.headers['content-disposition'].split('=')[1])
		const fileName = xlsxName || `${filename}.xlsx`
		if (res) {
			const blob = new Blob([res.data], { type: 'charset=utf-8' })
			const elink = document.createElement('a')
			elink.download = fileName
			elink.style.display = 'none'
			elink.href = URL.createObjectURL(blob)
			document.body.appendChild(elink)
			elink.click()
			URL.revokeObjectURL(elink.href) // 释放URL 对象0
			document.body.removeChild(elink)
		}
	})
}
