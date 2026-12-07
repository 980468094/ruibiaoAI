/**
 * 定义接口来定义对象的类型
 * `stores` 全部类型定义在这里
 */

// 用户信息
export interface UserInfosState {
	avatar: string;
	username: string;
	name: string;
	email: string;
	mobile: string;
	gender: string;
	kb_type: string,
	dept_info: {
		dept_id: number;
		dept_name: string;
	};
	role_info: any[];
	is_superuser: boolean;
	roles: string[];
}
export interface UserInfosStates {
	userInfos: UserInfosState;
	isSocketOpen: boolean
}

// 路由缓存列表
export interface KeepAliveNamesState {
	keepAliveNames: string[];
	cachedViews: string[];
}

// TagsView 路由列表
export interface TagsViewRoutesState {
	tagsViewRoutes: string[];
	isTagsViewCurrenFull: Boolean;
}

// 路由列表
export interface RoutesListState {
	routesList: string[];
	isColumnsMenuHover: Boolean;
	isColumnsNavHover: Boolean;
}

// 布局配置
export interface ThemeConfigState {
	isDrawer: boolean;
	primary: string;
	topBar: string;
	topBarColor: string;
	isTopBarColorGradual: boolean;
	menuBar: string;
	menuBarColor: string;
	isMenuBarColorGradual: boolean;
	columnsMenuBar: string;
	columnsMenuBarColor: string;
	isColumnsMenuBarColorGradual: boolean;
	isCollapse: boolean;
	isUniqueOpened: boolean;
	isFixedHeader: boolean;
	isFixedHeaderChange: boolean;
	isClassicSplitMenu: boolean;
	isLockScreen: boolean;
	lockScreenTime: number;
	isShowLogo: boolean;
	isShowLogoChange: boolean;
	isBreadcrumb: boolean;
	isTagsview: boolean;
	isBreadcrumbIcon: boolean;
	isTagsviewIcon: boolean;
	isCacheTagsView: boolean;
	isSortableTagsView: boolean;
	isShareTagsView: boolean;
	isFooter: boolean;
	isGrayscale: boolean;
	isInvert: boolean;
	isIsDark: boolean;
	isWartermark: boolean;
	wartermarkText: string;
	tagsStyle: string;
	animation: string;
	columnsAsideStyle: string;
	columnsAsideLayout: string;
	layout: string;
	globalTitle: string;
	globalViceTitle: string;
	globalI18n: string;
	globalComponentSize: string;
}
export interface ThemeConfigStates {
	themeConfig: ThemeConfigState;
}

export interface DictionaryStates {
	data: any;
	_loaded: boolean;
}
export interface ConfigStates {
	systemConfig: any;
	_loaded: boolean;
}

export interface FrontendMenu {
	arrayRouter: Array<any>;
	treeRouter:Array<any>;

	frameOutRoutes:Array<any>;

	frameInRoutes:Array<any>;
}
export interface ClientSideState {
	id?: number;
	title?: string;
	html?: string;
	contentJson?: any; // ProseMirror JSON
	contentFormat?: 'html' | 'json';
	word_count?: number;
	have_words?: number;
	isLoading?: boolean;
	progress?: string;
	[key: string]: any;
}

export interface BsSetStates {
	file_id: string;
	file_ids: number[];
	task_name: string;
	task_id: string;
	rightList: any[];
	clientSides: Record<number, ClientSideState>;
	tableData: any[];
	currentNode: any;
	// 当前选中的章节ID
	selectedChapterId?: number;
	// 标书类型：0=技术标, 1=商务标, 2=技术和商务混合
	bid_type?: number;
}