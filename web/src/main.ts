import { createApp } from 'vue';
import App from './App.vue';
import router from './router';
import { directive } from '/@/directive/index';
import { i18n } from '/@/i18n';
import other from '/@/utils/other';
import '/@/assets/style/tailwind.css'; // 先引入tailwind css, 以免element-plus冲突
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/@/theme/index.scss';
import mitt from 'mitt';
import VueGridLayout from 'vue-grid-layout';
import piniaPersist from 'pinia-plugin-persist';
// @ts-ignore
import fastCrud from './settings.ts';
import pinia from './stores';
// @ts-ignore
import eIconPicker, { iconList, analyzingIconForIconfont } from 'e-icon-picker';
import 'e-icon-picker/icon/default-icon/symbol.js'; //基本彩色图标库
import 'e-icon-picker/index.css'; // 基本样式，包含基本图标
import 'font-awesome/css/font-awesome.min.css';
import elementPlus from 'e-icon-picker/icon/ele/element-plus.js'; //element-plus的图标
import fontAwesome470 from 'e-icon-picker/icon/fontawesome/font-awesome.v4.7.0.js'; //fontAwesome470的图标
import eIconList from 'e-icon-picker/icon/default-icon/eIconList.js';
import iconfont from '/@/assets/iconfont/iconfont.json'; //引入json文件
// 先引入上游通用图标，再引入自有图标：两者存在同名类（icon-xitongshezhi）时以自有图标为准
import '/@/assets/iconfont-vn/iconfont.css'; // vue-next-admin 通用图标（本地随包分发，不再走 alicdn CDN）
import '/@/assets/iconfont/iconfont.css'; //引入css
import VXETable from 'vxe-table'
import 'vxe-table/lib/style.css'

import '/@/assets/style/reset.scss';
import 'element-tree-line/dist/style.css'
let forIconfont = analyzingIconForIconfont(iconfont); //解析class
iconList.addIcon(forIconfont.list); // 添加项目自带的 iconfont 图标
iconList.addIcon(elementPlus); // 添加element plus的图标
iconList.addIcon(fontAwesome470); // 添加fontAwesome 470版本的图标

let app = createApp(App);

// ── 全局错误捕获三件套：Vue 组件错误 / JS 运行时+资源错误 / 未处理的 Promise 拒绝 ──
// 统一经 utils/logger.ts 上报后端（POST /api/system/frontend_error/），生产环境错误不再不可见
import { logger } from '/@/utils/logger';
app.config.errorHandler = (err: unknown, _instance, info: string) => {
	const error = err instanceof Error ? err : new Error(String(err));
	logger.error(`[Vue] ${info}: ${error.message}`, error);
};
window.addEventListener('error', (event) => {
	// 资源加载错误（img/script/link）没有 error.message，单独标注
	if (event.target && (event.target as HTMLElement).tagName && event.message === '') {
		const target = event.target as HTMLElement;
		logger.error(`[资源加载失败] <${target.tagName.toLowerCase()}> ${target.outerHTML?.slice(0, 200)}`);
	} else {
		logger.error(`[JS] ${event.message}`, event.error);
	}
});
window.addEventListener('unhandledrejection', (event) => {
	const reason = event.reason;
	logger.error(`[Promise] ${reason?.message || String(reason)}`, reason instanceof Error ? reason : undefined);
});

app.use(eIconPicker, {
	addIconList: eIconList, //全局添加图标
	removeIconList: [], //全局删除图标
	zIndex: 3100, //选择器弹层的最低层,全局配置
});

pinia.use(piniaPersist);
directive(app);
other.elSvg(app);

app.use(VXETable)
app.use(pinia).use(router).use(ElementPlus, { i18n: i18n.global.t }).use(i18n).use(VueGridLayout).use(fastCrud).mount('#app');

app.config.globalProperties.mittBus = mitt();

// 注释编号:framework__main472414:代码开始行
// 功能说明:取消Dialog被触发关闭的功能
app._context.components.ElDialog.props.closeOnClickModal.default = false   //配置elmentplus之Dialog点击遮罩层点击不关闭
app._context.components.ElDialog.props.closeOnPressEscape.default = false;  //配置elmentplus之Dialog按Esc健不关闭
// 注释编号:framework__main472414:代码结束行

// 注释编号:workspace.json__main552310:导入字段只读的配置效果就是，在添加和编辑时都看不到这个字段，而查看可以看到该字段
import { readonlyRegisterMergeColumnPlugin } from "/@/custom/readOnyMethod";
readonlyRegisterMergeColumnPlugin();  //导入之后执行

// 注释编号:framework__main292016:导入自定义字段类型IP地址字段ipInputFieldTyps并执行进行全局暴露
import {ipInputFieldTyps} from "/@/custom/ipInputFieldType"
ipInputFieldTyps();


// 注释编号:framework__main071411:导入对日期类型type的特殊处理
import { customDateRegisterMergeColumnPlugin } from "/@/custom/customDate";
customDateRegisterMergeColumnPlugin();  //导入之后执行

// 注释编号:framework__main220812:导入全局的columns的配置
import { columnRegisterMergeColumnPlugin } from "/@/custom/customColumns";
columnRegisterMergeColumnPlugin();  //导入之后执行

