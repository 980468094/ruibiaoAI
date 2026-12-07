import {createRouter, createWebHashHistory} from 'vue-router';
import NProgress from 'nprogress';
import 'nprogress/nprogress.css';
import pinia from '/@/stores/index';
import {storeToRefs} from 'pinia';
import {useKeepALiveNames} from '/@/stores/keepAliveNames';
import {useRoutesList} from '/@/stores/routesList';
import {Session} from '/@/utils/storage';
import {dynamicRoutes, notFoundAndNoPower, staticRoutes} from '/@/router/route';
import {initFrontEndControlRoutes, initPublicRoutes} from '/@/router/frontEnd';
import {useTagsViewRoutes} from "/@/stores/tagsViewRoutes";
import {logger} from "/@/utils/logger";

/**
 * 业务菜单为前端固定静态路由（/@/router/businessRoutes.ts），按角色 key 过滤，
 * 不再依赖后端 `/api/system/menu/web_router/` 返回。
 */

/**
 * 创建一个可以被 Vue 应用程序使用的路由实例
 * @method createRouter(options: RouterOptions): Router
 * @link 参考：https://next.router.vuejs.org/zh/api/#createrouter
 */
export const router = createRouter({
    history: createWebHashHistory(),
    /**
     * 说明：
     * 1、notFoundAndNoPower 默认添加 404、401 界面，防止一直提示 No match found for location with path 'xxx'
     * 2、frontEnd.ts(前端控制路由) 中也需要加 notFoundAndNoPower 404、401 界面。
     *    防止 404、401 不在 layout 布局中，不设置的话，404、401 界面将全屏显示
     */
    routes: [
        ...notFoundAndNoPower,
        ...staticRoutes,
    ]
});

/**
 * 路由多级嵌套数组处理成一维数组
 * @param arr 传入路由菜单数据数组
 * @returns 返回处理后的一维路由菜单数组
 */
export function formatFlatteningRoutes(arr: any) {
    if (arr.length <= 0) return false;
    for (let i = 0; i < arr.length; i++) {
        if (arr[i].children) {
            arr = arr.slice(0, i + 1).concat(arr[i].children, arr.slice(i + 1));
        }
    }
    return arr;
}

/**
 * 一维数组处理成多级嵌套数组（只保留二级：也就是二级以上全部处理成只有二级，keep-alive 支持二级缓存）
 * @description isKeepAlive 处理 `name` 值，进行缓存。顶级关闭，全部不缓存
 * @link 参考：https://v3.cn.vuejs.org/api/built-in-components.html#keep-alive
 * @param arr 处理后的一维路由菜单数组
 * @returns 返回将一维数组重新处理成 `定义动态路由（dynamicRoutes）` 的格式
 */
export function formatTwoStageRoutes(arr: any) {
    if (arr.length <= 0) return false;
    const newArr: any = [];
    const cacheList: Array<string> = [];
    arr.forEach((v: any) => {
        if (v.path === '/') {
            newArr.push({component: v.component,name: v.name,path: v.path,redirect: v.redirect,meta: v.meta,children: []});
        } else {
            // 判断是否是动态路由（xx/:id/:name），用于 tagsView 等中使用
            // 修复：https://gitee.com/lyt-top/vue-next-admin/issues/I3YX6G
            if (v.path.indexOf('/:') > -1) {
                v.meta['isDynamic'] = true;
                v.meta['isDynamicPath'] = v.path;
            }
            newArr[0].children.push({...v});
            // 存 name 值，keep-alive 中 include 使用，实现路由的缓存
            // 路径：/@/layout/routerView/parent.vue
            if (newArr[0].meta.isKeepAlive && v.meta.isKeepAlive && v.component_name != "") {
                cacheList.push(v.name);
                const stores = useKeepALiveNames(pinia);
                stores.setCacheKeepAlive(cacheList);
            }
        }
    });
    return newArr;
}

// 路由加载前
router.beforeEach(async (to, from, next) => {
    NProgress.configure({showSpinner: false});
    if (to.meta.title) NProgress.start();
    const token = Session.get('token');
    // 未登录：公共菜单页面（与登录后一致的应用页面）均可自由浏览，点菜单不弹登录；
    // 登录提示改由页内操作触发（requireLogin / 匿名 401 页内弹窗），不在导航时拦截
    if (!token) {
        Session.clear();
        const storesRoutesList = useRoutesList(pinia);
        const publicReady = storesRoutesList.routesList.length > 0;
        // 首次进入：注册匿名公共路由（layout + 公共菜单），幂等
        if (!publicReady) initPublicRoutes();
        if (!publicReady || to.path === '/') {
            // 首次注册路由后需重新解析目标；/ 重定向到应用首页
            next({path: '/documentSet', query: to.query, replace: true});
        } else {
            next();
        }
        NProgress.done();
        return;
    }
    // 已登录访问旧登录路径兜底（route.ts 已将 /login 重定向到主页）
    if (to.path === '/login') {
        next('/documentSet');
        NProgress.done();
        return;
    }
    const storesRoutesList = useRoutesList(pinia);
    const {routesList} = storeToRefs(storesRoutesList);
    if (routesList.value.length === 0) {
        // 已在 /401 无权限页：直接放行，避免反复初始化路由/循环跳转
        if (to.path === '/401') {
            next();
            NProgress.done();
            return;
        }
        try {
            await initFrontEndControlRoutes();
        } catch (error) {
            // 路由初始化接口失败（后端异常/网络断）：原先产生 unhandled rejection、
            // 导航静默中止用户白屏。现在记录日志并落到 401 页兜底
            logger.error('路由初始化失败', {error: String(error)});
            next('/401');
            NProgress.done();
            return;
        }
        // 兜底：初始化后仍无菜单（无角色/无权限用户），
        // 跳转到已注册的 /401 无权限页，避免落到 404/白屏
        if (routesList.value.length === 0) {
            next('/401');
            NProgress.done();
            return;
        }
        next({ path: to.path, query: to.query });
    } else {
        // 路由已初始化，直接放行
        next();
    }
});

// 路由加载后
router.afterEach(() => {
    NProgress.done();
});

// 导出路由
export default router;
