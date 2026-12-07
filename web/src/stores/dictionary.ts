import { defineStore } from 'pinia';
import { DictionaryStates } from './interface';
import { request } from '../utils/service';

export const urlPrefix = '/api/init/dictionary/';
export const BUTTON_VALUE_TO_COLOR_MAPPING: any = {
	1: 'success',
	true: 'success',
	0: 'danger',
	false: 'danger',
	Search: 'warning', // 查询
	Update: 'primary', // 编辑
	Create: 'success', // 新增
	Retrieve: 'info', // 单例
	Delete: 'danger', // 删除
};

export function getButtonSettings(objectSettings: any) {
	return objectSettings.map((item: any) => ({
		label: item.label,
		value: item.value,
		color: item.color || BUTTON_VALUE_TO_COLOR_MAPPING[item.value],
	}));
}

/**
 * 字典管理数据
 * 字典数据与登录态无关，会话内拉取一次即可（_loaded 幂等）；
 * 字典管理页编辑后可传 force=true 强制刷新。
 * @methods getSystemDictionarys 获取系统字典数据
 */
export const DictionaryStore = defineStore('Dictionary', {
	state: (): DictionaryStates => ({
		data: {},
		_loaded: false,
	}),
	actions: {
		async getSystemDictionarys(force = false) {
			if (this._loaded && !force) return this.data;
			const ret: any = await request({
				url: '/api/init/dictionary/?dictionary_key=all',
				method: 'get',
			});
			const dataList = ret.data;
			dataList.forEach((item: any) => {
				let childrens = item.children;
				childrens.forEach((children: any) => {
					switch (children.type) {
						case 1:
							children.value = Number(children.value);
							break;
						case 6:
							children.value = children.value === 'true';
							break;
					}
				});
				this.data[item.value] = childrens;
			});
			this._loaded = true;
			return this.data;
		},
	},
});
