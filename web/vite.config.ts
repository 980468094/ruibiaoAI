import { resolve } from 'path';
import { defineConfig, loadEnv, ConfigEnv } from 'vite';
import vue from '@vitejs/plugin-vue';
import vueSetupExtend from 'vite-plugin-vue-setup-extend';
import vueJsx from '@vitejs/plugin-vue-jsx'

const pathResolve = (dir: string) => {
	return resolve(__dirname, '.', dir);
};

const alias: Record<string, string> = {
	'/@': pathResolve('./src/'),
	'@views': pathResolve('./src/views'),
	'vue-i18n': 'vue-i18n/dist/vue-i18n.cjs.js',
};

const viteConfig = defineConfig((mode: ConfigEnv) => {
	// 用 __dirname（web/ 目录）而非 process.cwd()。
	// cwd 取决于执行命令时所在目录，从 IDE 或上级目录启动时会指向别处，
	// 导致读到不同的 .env、根目录错位。
	const env = loadEnv(mode.mode, __dirname);
	// dev server 允许的 Host 头。默认只放行 localhost / 127.0.0.1，
	// 通过隧道、容器域名或自定义域名访问时，在 .env 里用逗号分隔配置，
	// 例如 VITE_DEV_ALLOWED_HOSTS=.example.com,dev.example.com
	const allowedHosts = (env.VITE_DEV_ALLOWED_HOSTS || '')
		.split(',')
		.map((host) => host.trim())
		.filter(Boolean);
	return {
		plugins: [vue(), vueJsx(), vueSetupExtend()],
		root: __dirname,
		resolve: { alias },
		// dev 模式固定 '/'。内网穿透后页面是以 https://dev.域名 访问的，
		// 相对 base './' 会让资源解析依赖当前页面路径，在多级路由下失效。
		base: mode.command === 'serve' ? '/' : env.VITE_PUBLIC_PATH,
		optimizeDeps: {
			include: ['element-plus/es/locale/lang/zh-cn', 'element-plus/es/locale/lang/en', 'element-plus/es/locale/lang/zh-tw','vditor'],
		},
		server: {
			host: '0.0.0.0',
			port: env.VITE_PORT as unknown as number,
			open: true,
			hmr: true,
			// 允许通过隧道/自定义域名访问。Vite 默认只响应 localhost / IP 的 Host 头，
			// 经隧道转发后 Host 变成公网域名会被拦截（Blocked request）。
			// 以 '.' 开头表示放行该域名及其所有子域。
			allowedHosts,
			proxy: {
				// 备用：把 /zd-api 前缀转发到本地后端。
				// 外网经穿透访问时，若 .env.development 里 VITE_API_URL 仍写 127.0.0.1:8041，
				// 访客浏览器会去请求它自己本机的 8041，必然失败；
				// 此时把 VITE_API_URL 改为 '/zd-api/' 即可走同源转发（只需一条穿透隧道）。
				'/zd-api': {
					target: 'http://127.0.0.1:8041',
					changeOrigin: true,
					rewrite: (path) => path.replace(/^\/zd-api/, ''),
				},
			},
		},
		build: {
			outDir: env.VITE_DIST_PATH || 'dist',
			chunkSizeWarningLimit: 3000, // 主入口含 element-plus 全家桶约 2.6MB，调高避免误报警告
			rollupOptions: {
				output: {
					entryFileNames: `assets/[name].[hash].js`,
					chunkFileNames: `assets/[name].[hash].js`,
					assetFileNames: `assets/[name].[hash].[ext]`,
					compact: true,
					manualChunks: {
						vue: ['vue', 'vue-router', 'pinia'],
						echarts: ['echarts'],
					},
				},
			},
		},
		css: { preprocessorOptions: { css: { charset: false } } },
		define: {
			__VUE_I18N_LEGACY_API__: JSON.stringify(false),
			__VUE_I18N_FULL_INSTALL__: JSON.stringify(false),
			__INTLIFY_PROD_DEVTOOLS__: JSON.stringify(false),
			__VERSION__: JSON.stringify(process.env.npm_package_version),
		},
	};
});

export default viteConfig;
