import axios, { AxiosInstance, AxiosRequestConfig } from 'axios';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Session } from '/@/utils/storage';
import { logger } from '/@/utils/logger';
import qs from 'qs';

// 创建axios实例
const service: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_URL,
  timeout: 10000, // 10秒超时
  headers: { 'Content-Type': 'application/json' },
  paramsSerializer: {
    serialize(params) {
      return qs.stringify(params, { allowDots: true });
    },
  },
});

// 请求拦截器
service.interceptors.request.use(
  (config: AxiosRequestConfig) => {
    // 添加token
    const token = Session.get('token');
    if (token) {
      config.headers!['Authorization'] = `JWT ${token}`;
    }
    return config;
  },
  (error) => {
    // 请求错误处理
    logger.error('请求错误:', error);
    ElMessage.error('请求发送失败，请检查网络连接');
    return Promise.reject(error);
  }
);

// 响应拦截器
service.interceptors.response.use(
  (response) => {
    // 文件下载（blob / arraybuffer）直接放行，不走业务码判断
    if (response.config.responseType === 'blob' || response.config.responseType === 'arraybuffer' || response.data instanceof Blob) {
      return response.data;
    }

    const res = response.data;

    // 成功响应处理
    if (res.code === 2000 || res.code === 200) {
      return res;
    }
    
    // 业务错误处理
    logger.error('业务错误:', res);
    
    // token过期或账号异地登录
    if (res.code === 401 || res.code === 4001) {
      Session.clear();
      window.location.href = import.meta.env.VITE_PUBLIC_PATH;
      ElMessageBox.alert('你已被登出，请重新登录', '提示', {
        confirmButtonText: '确定',
        type: 'warning'
      }).catch(() => {});
      return Promise.reject(res);
    }
    
    // 其他业务错误
    ElMessage.error(res.message || '业务处理失败');
    return Promise.reject(res);
  },
  (error) => {
    // 响应错误处理
    logger.error('响应错误:', error);

    // 请求被主动取消（AbortController.abort()）— 静默，不弹错误提示
    if (axios.isCancel(error)) {
      return Promise.reject(error);
    }

    let errorMessage = '接口请求失败';

    if (error.code === 'ECONNABORTED') {
      errorMessage = '网络请求超时，请稍后再试';
    } else if (error.message === 'Network Error') {
      errorMessage = '网络连接错误，请检查网络';
    } else if (error.response) {
      // 服务器返回了错误状态码
      switch (error.response.status) {
        case 400:
          errorMessage = '请求参数错误';
          break;
        case 401:
          errorMessage = '未授权，请登录';
          break;
        case 403:
          errorMessage = '拒绝访问';
          break;
        case 404:
          errorMessage = '请求资源不存在';
          break;
        case 500:
          errorMessage = '服务器内部错误';
          break;
        default:
          errorMessage = `服务器错误: ${error.response.status}`;
      }
      
      // 尝试显示服务器返回的错误信息
      if (error.response.data?.message) {
        errorMessage += ` (${error.response.data.message})`;
      }
    }
    
    ElMessage.error(errorMessage);
    return Promise.reject(error);
  }
);

export default service;