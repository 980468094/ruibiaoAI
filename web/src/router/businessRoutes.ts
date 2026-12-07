import { RouteRecordRaw } from 'vue-router';

/**
 * 业务静态路由表（前端固定菜单）
 *
 * 背景：侧边栏菜单原先由后端 `/api/system/menu/web_router/` 按角色-菜单表（zd_role_menu_permission）
 * 返回动态生成，配置繁琐且换环境依赖 DB 初始化。现改为前端固定路由，按角色 key（meta.roles）
 * 过滤可见性；`meta.superOnly: true` 表示仅 superuser 可见；未声明 roles 的路由对所有角色可见。
 *
 * 注意：
 * - 后端 API 鉴权不依赖菜单表，仍由 MenuButton + RoleMenuButtonPermission + ApiWhiteList 控制，
 *   因此本表只影响「导航与路由注册」，不是安全边界。
 * - 路由数据来源为 zd_system_menu 表快照（2026-09），path / name（component_name）/ 图标 / cache 逐条保真迁移：
 *   - 资信库 hidden 子路由 path 中的 `{credit_id}` 为历史占位字面量，页面实际通过 query.id 取参，
 *     这些路由仅作为按钮权限挂点保留，正常业务不直接导航到它们。
 *   - 企业知识库（DB 中已 status=False 禁用）与「图片」伪组件路由（/api/gallery/images/）未迁移。
 *   - 「财务」路由存在两条重复记录（id=6/33），保留 id=6（name='finances'）。
 */

export const businessRoutes: Array<RouteRecordRaw> = [
	// ==================== 业务菜单 ====================
	{
		path: '/home',
		name: 'home',
		component: () => import('/@/views/system/documentSet/add.vue'),
		meta: {
			title: 'AI标书编写',
			isHide: false,
			isKeepAlive: false,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-shuju',
		},
	},
	{
		path: '/api/credit/libraries/',
		name: 'credit/libraries',
		component: () => import('/@/views/system/creditInformation/index.vue'),
		meta: {
			title: '企业资信库',
			isHide: false,
			isKeepAlive: true,
			isAffix: false,
			isIframe: false,
			roles: ['admin'],
			icon: 'iconfont icon-diannao101',
		},
		children: [
			{
				path: '/api/credit/libraries/{credit_id}/company-info/',
				name: 'credit/libraries/{credit_id}/company-info',
				component: () => import('/@/views/system/creditInformation/baseInfo/index.vue'),
				meta: { title: '企业信息', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{credit_id}/qualifications/',
				name: 'credit/libraries/{credit_id}/qualifications',
				component: () => import('/@/views/system/creditInformation/businessLicense/index.vue'),
				meta: { title: '企业资质', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{id}/performances/',
				name: 'credit/libraries/{id}/performances',
				component: () => import('/@/views/system/creditInformation/industryStandard/index.vue'),
				meta: { title: '企业业绩', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{id}/finances/',
				name: 'finances',
				component: () => import('/@/views/system/creditInformation/financialInfor/index.vue'),
				meta: { title: '财务', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{id}/staff/',
				name: 'credit/libraries/{id}/staff',
				component: () => import('/@/views/system/creditInformation/projectPer/index.vue'),
				meta: { title: '人员', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{credit_id}/honors/',
				name: 'credit/libraries/{credit_id}/honors',
				component: () => import('/@/views/system/creditInformation/projectPerformance/index.vue'),
				meta: { title: '荣誉', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{id}/patents/',
				name: 'credit/libraries/{id}/patents',
				component: () => import('/@/views/system/creditInformation/enterprisePatent/index.vue'),
				meta: { title: '专利', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/libraries/{credit_id}/others/',
				name: 'credit/libraries/{credit_id}/others',
				component: () => import('/@/views/system/creditInformation/otherDocuments/index.vue'),
				meta: { title: '其他', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/api/credit/business_template/',
				name: 'credit/business_template/',
				component: () => import('/@/views/system/creditInformation/businessTemplate/index.vue'),
				meta: { title: '商务模板', isHide: true, isKeepAlive: true, isIframe: false, roles: ['admin'] },
			},
			{
				path: '/creditInformation/add',
				name: 'creditInformation/add',
				component: () => import('/@/views/system/creditInformation/add.vue'),
				meta: { title: '企业资信信息页', isHide: true, isKeepAlive: false, isIframe: false, roles: ['admin'] },
			},
		],
	},
	{
		path: '/personKnowledge',
		name: 'personKnowledge',
		component: () => import('/@/views/system/personKnowledge/index.vue'),
		meta: {
			title: '个人知识库',
			isHide: false,
			isKeepAlive: true,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-file',
		},
		children: [
			{
				path: '/personKnowledge/list',
				name: 'personKnowledge/list',
				component: () => import('/@/views/system/personKnowledge/components/index.vue'),
				meta: { title: '知识库文档', isHide: true, isKeepAlive: false, isIframe: false },
			},
		],
	},
	{
		path: '/api/gallery/galleries/',
		name: 'gallery/galleries',
		component: () => import('/@/views/system/privateImgManage/index.vue'),
		meta: {
			title: '个人图库',
			isHide: false,
			isKeepAlive: true,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-crew_feature',
		},
	},
	{
		path: '/documentSet',
		name: 'documentSet',
		component: () => import('/@/views/system/documentSet/index.vue'),
		meta: {
			title: '我的标书',
			isHide: false,
			isKeepAlive: true,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-jiliandongxuanzeqi',
		},
	},
	{
		path: '/help',
		name: 'help',
		component: () => import('/@/views/system/help/index.vue'),
		meta: {
			title: '使用手册',
			isHide: true,
			isKeepAlive: false,
			isAffix: false,
			isIframe: false,
			icon: 'ele-QuestionFilled',
		},
	},
	{
		path: '/personal',
		name: 'personal',
		component: () => import('/@/views/system/personal/index.vue'),
		meta: {
			title: '个人中心',
			isHide: true,
			isKeepAlive: true,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-jiliandongxuanzeqi',
		},
	},
	{
		path: '/billing',
		name: 'billing',
		component: () => import('/@/views/system/billing/index.vue'),
		meta: {
			title: '会员中心',
			isHide: true,
			isKeepAlive: false,
			isAffix: false,
			isIframe: false,
			icon: 'iconfont icon-jiliandongxuanzeqi',
		},
	},
	// ==================== 系统管理（仅 superuser） ====================
	{
		path: '/system',
		name: 'system',
		component: () => import('/@/layout/routerView/parent.vue'),
		meta: {
			title: '系统管理',
			isHide: false,
			isKeepAlive: false,
			isAffix: false,
			isIframe: false,
			superOnly: true,
			icon: 'iconfont icon-xitongshezhi',
		},
		children: [
			{
				path: '/menu',
				name: 'menu',
				component: () => import('/@/views/system/menu/index.vue'),
				meta: { title: '菜单管理', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'iconfont icon-caidan' },
			},
			{
				path: '/dept',
				name: 'dept',
				component: () => import('/@/views/system/dept/index.vue'),
				meta: { title: '部门管理', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'ele-OfficeBuilding' },
			},
			{
				path: '/role',
				name: 'role',
				component: () => import('/@/views/system/role/index.vue'),
				meta: { title: '角色管理', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'ele-ColdDrink' },
			},
			{
				path: '/apiWhiteList',
				name: 'whiteList',
				component: () => import('/@/views/system/whiteList/index.vue'),
				meta: { title: '接口白名单', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'ele-SetUp' },
			},
			{
				path: '/config',
				name: 'config',
				component: () => import('/@/views/system/config/index.vue'),
				meta: { title: '系统设置', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'iconfont icon-system' },
			},
			{
				path: '/dictionary',
				name: 'dictionary',
				component: () => import('/@/views/system/dictionary/index.vue'),
				meta: { title: '字典管理', isHide: false, isKeepAlive: false, isIframe: false, superOnly: true, icon: 'iconfont icon-dict' },
			},
		],
	},
];
