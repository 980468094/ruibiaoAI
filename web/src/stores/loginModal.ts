import { defineStore } from 'pinia';
import { Session } from '/@/utils/storage';

/**
 * 登录弹窗状态
 *
 * 登录改为「应用首页公开 + 页内弹窗」后，弹窗可见性用全局 store 管理而非 URL 标记：
 * 匿名可自由浏览公共菜单页面（点菜单不弹窗），仅在页内操作需鉴权内容时调用 open() 弹出；
 * 即使页面组件被复用（不重新 mount），弹窗也能响应式弹出。
 */
export const useLoginModal = defineStore('loginModal', {
	state: () => ({
		visible: false,
	}),
	actions: {
		open() {
			this.visible = true;
		},
		close() {
			this.visible = false;
		},
		/**
		 * 页内操作鉴权门控：已登录返回 true 放行；未登录弹出登录框并返回 false。
		 * 各页面在执行需鉴权的操作（新建/上传/生成等）前调用，
		 * `if (!useLoginModal().requireLogin()) return;` 即可实现「点内容才提示登录」。
		 */
		requireLogin(): boolean {
			if (Session.get('token')) return true;
			this.visible = true;
			return false;
		},
	},
});