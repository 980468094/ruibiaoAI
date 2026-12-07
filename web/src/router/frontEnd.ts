import { RouteRecordRaw } from 'vue-router';
import { storeToRefs } from 'pinia';
import { formatTwoStageRoutes, formatFlatteningRoutes, router } from '/@/router/index';
import { dynamicRoutes, notFoundAndNoPower } from '/@/router/route';
import pinia from '/@/stores/index';
import { Session } from '/@/utils/storage';
import { useUserInfo } from '/@/stores/userInfo';
import { useTagsViewRoutes } from '/@/stores/tagsViewRoutes';
import { useRoutesList } from '/@/stores/routesList';
import { NextLoading } from '/@/utils/loading';
import { BtnPermissionStore } from '/@/stores/btnPermission';
import { SystemConfigStore } from '/@/stores/systemConfig';
import { useDeptInfoStore } from '/@/stores/modules/dept';
import { DictionaryStore } from '/@/stores/dictionary';

// 前端控制路由（业务菜单为前端固定静态路由，见 businessRoutes.ts）

/**
 * 判断当前用户是否可访问该路由（用于路由注册与侧边栏显示，同一套规则）
 * - superuser：全部放行
 * - meta.superOnly：仅 superuser
 * - meta.roles：与用户角色 key 求交集
 * - 未声明 roles：所有角色可见
 */
export function canAccess(route: any, user: any): boolean {
	if (user.is_superuser) return true;
	if (route.meta?.superOnly) return false;
	const roles = route.meta?.roles;
	if (!roles || roles.length === 0) return true;
	return (user.roles || []).some((role: string) => roles.includes(role));
}

/**
 * 递归过滤用户有权访问的路由（保持树形结构）
 */
export function filterRoutesByUser(routes: any, user: any): any[] {
	const menu: any = [];
	routes.forEach((route: any) => {
		if (!canAccess(route, user)) return;
		const item = { ...route };
		if (item.children) item.children = filterRoutesByUser(item.children, user);
		menu.push(item);
	});
	return menu;
}

/**
 * 前端控制路由：初始化方法，防止刷新时路由丢失
 * @method  NextLoading 界面 loading 动画开始执行
 * @method useUserInfo(pinia).setUserInfos() 触发初始化用户信息 pinia
 * @method 预加载基础数据 store（按钮权限/系统配置/部门/字典）
 * @method setAddRoute 添加动态路由（按用户过滤后）
 * @method setFilterMenuAndCacheTagsViewRoutes 设置过滤后的路由到 pinia routesList 中
 */
export async function initFrontEndControlRoutes() {
	// 界面 loading 动画开始执行
	if (window.nextLoading === undefined) NextLoading.start();
	// 无 token 停止执行下一步
	if (!Session.get('token')) return false;
	// 触发初始化用户信息 pinia
	// https://gitee.com/lyt-top/vue-next-admin/issues/I5F1HP
	await useUserInfo(pinia).setUserInfos();
	// 预加载基础数据（原 getBackEndControlRoutes 顺带拉取的部分）
	BtnPermissionStore().getBtnPermissionStore();
	// 登录态下拉全量配置（匿名首拉已在登录页完成，这里必须 force 覆盖）
	SystemConfigStore().getSystemConfigs(true);
	useDeptInfoStore().requestDeptInfo();
	DictionaryStore().getSystemDictionarys();
	// 无登录权限时，添加判断
	// https://gitee.com/lyt-top/vue-next-admin/issues/I64HVO
	if (useUserInfo().userInfos.role_info.length <= 0) return Promise.resolve(true);
	// 添加动态路由
	await setAddRoute();
	// 设置过滤后的路由到 pinia routesList 中（已处理成多级嵌套路由）及缓存多级嵌套数组处理后的一维数组
	await setFilterMenuAndCacheTagsViewRoutes();
}

/**
 * 匿名公共路由初始化（未登录产品主页）
 *
 * 主页直接使用登录后落地的应用首页（/documentSet），未登录也可浏览：
 * 仅注册 layout + 按「匿名用户」过滤后的公共菜单（不拉取用户信息/字典等鉴权接口），
 * 侧边栏展示公共菜单；点击需鉴权的功能由路由守卫弹登录框。
 * 登录后 account/phone 会调 initFrontEndControlRoutes() 重新注册完整路由覆盖此处。
 * 幂等：routesList 已填充则跳过。
 */
export function initPublicRoutes() {
	const storesRoutesList = useRoutesList(pinia);
	if (storesRoutesList.routesList.length > 0) return;
	const anon = { is_superuser: false, roles: [] };
	const filterRouteEnd: any = formatTwoStageRoutes(formatFlatteningRoutes(dynamicRoutes));
	filterRouteEnd[0].redirect = '/documentSet';
	filterRouteEnd[0].children = [...filterRoutesByUser(filterRouteEnd[0].children, anon), ...notFoundAndNoPower];
	filterRouteEnd.forEach((route: RouteRecordRaw) => router.addRoute(route));
	storesRoutesList.setRoutesList(filterRoutesByUser(dynamicRoutes[0].children, anon));
	useTagsViewRoutes(pinia).setTagsViewRoutes(
		formatTwoStageRoutes(formatFlatteningRoutes(filterRoutesByUser(dynamicRoutes, anon)))[0].children
	);
}

/**
 * 添加动态路由
 * @method router.addRoute
 * @description 此处循环为 dynamicRoutes（/@/router/route）第一个顶级 children 的路由一维数组，非多级嵌套
 * @link 参考：https://next.router.vuejs.org/zh/api/#addroute
 */
export async function setAddRoute() {
	await setFilterRouteEnd().forEach((route: RouteRecordRaw) => {
		router.addRoute(route);
	});
}

/**
 * 获取按当前用户过滤后的路由数组，进行对原路由的替换
 * @description 替换 dynamicRoutes（/@/router/route）第一个顶级 children 的路由
 * @returns 返回替换后的路由数组
 */
export function setFilterRouteEnd() {
	const stores = useUserInfo(pinia);
	const { userInfos } = storeToRefs(stores);
	let filterRouteEnd: any = formatTwoStageRoutes(formatFlatteningRoutes(dynamicRoutes));
	// notFoundAndNoPower 防止 404、401 不在 layout 布局中，不设置的话，404、401 界面将全屏显示
	// 关联问题 No match found for location with path 'xxx'
	filterRouteEnd[0].children = [...filterRoutesByUser(filterRouteEnd[0].children, userInfos.value), ...notFoundAndNoPower];
	return filterRouteEnd;
}

/**
 * 缓存多级嵌套数组处理后的一维数组
 * @description 用于 tagsView、菜单搜索中：未过滤隐藏的(isHide)
 */
export function setCacheTagsViewRoutes() {
	const stores = useUserInfo(pinia);
	const storesTagsView = useTagsViewRoutes(pinia);
	const { userInfos } = storeToRefs(stores);
	const rolesRoutes = filterRoutesByUser(dynamicRoutes, userInfos.value);
	// 添加到 pinia setTagsViewRoutes 中
	storesTagsView.setTagsViewRoutes(formatTwoStageRoutes(formatFlatteningRoutes(rolesRoutes))[0].children);
}

/**
 * 设置过滤后的路由到 pinia routesList 中（已处理成多级嵌套路由）及缓存多级嵌套数组处理后的一维数组
 * @description 用于左侧菜单、横向菜单的显示
 * @description 用于 tagsView、菜单搜索中：未过滤隐藏的(isHide)
 */
export function setFilterMenuAndCacheTagsViewRoutes() {
	const stores = useUserInfo(pinia);
	const storesRoutesList = useRoutesList(pinia);
	const { userInfos } = storeToRefs(stores);
	storesRoutesList.setRoutesList(filterRoutesByUser(dynamicRoutes[0].children, userInfos.value));
	setCacheTagsViewRoutes();
}
