import { defineStore } from 'pinia';
import { ConfigStates } from './interface';
import { request } from '../utils/service';
export const urlPrefix = '/api/init/settings/';

/**
 * 系统配置数据
 * 登录页（匿名）与登录后（带 token 全量）返回内容不同：
 * - 匿名首拉（登录页/SSO 回退）：getSystemConfigs()，会话内幂等
 * - 登录成功/路由初始化后：getSystemConfigs(true) 强制刷新，拿全量配置
 * @methods getSystemConfigs 获取系统配置数据
 */
export const SystemConfigStore = defineStore('SystemConfig', {
	state: (): ConfigStates => ({
		systemConfig: {},
		_loaded: false,
	}),
	actions: {
		async getSystemConfigs(force = false) {
			if (this._loaded && !force) return this.systemConfig;
			const ret: any = await request({
				url: urlPrefix,
				method: 'get',
			});
			this.systemConfig = JSON.parse(JSON.stringify(ret.data));
			this._loaded = true;
			return this.systemConfig;
		},
	},
});
