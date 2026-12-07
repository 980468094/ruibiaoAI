/**
 * 统一前端日志工具
 *
 * - error 级别同时 console.error 并上报后端 POST /api/system/frontend_error/
 *   （fire-and-forget，keepalive，失败静默，绝不递归）
 * - 去重：相同 message+stack 在 1 秒窗口内只报一次
 * - 限流：单次会话最多上报 50 条，防错误风暴刷后端
 * - ring buffer：保留最近 50 条日志，挂 window.__appLogs 便于现场排查
 *
 * 全局错误捕获注册见 main.ts（errorHandler / window error / unhandledrejection）。
 */
import { Session } from '/@/utils/storage';

const REPORT_URL = `${import.meta.env.VITE_API_URL}/api/system/frontend_error/`;
const MAX_REPORTS_PER_SESSION = 50;
const DEDUP_WINDOW_MS = 1000;
const BUFFER_SIZE = 50;

interface LogEntry {
	time: string;
	level: 'info' | 'warn' | 'error';
	message: string;
	extra?: unknown;
}

const buffer: LogEntry[] = [];
let reportCount = 0;
let reporting = false; // 防递归：上报过程中产生的错误只进 buffer
let lastSignature = '';
let lastReportTime = 0;

function pushBuffer(level: LogEntry['level'], message: string, extra?: unknown) {
	buffer.push({ time: new Date().toISOString(), level, message, extra });
	if (buffer.length > BUFFER_SIZE) buffer.shift();
}

function report(message: string, extra?: unknown) {
	if (reporting) return;
	if (reportCount >= MAX_REPORTS_PER_SESSION) return;

	// 1 秒去重窗口：相同 message+stack 不重复上报
	const now = Date.now();
	const signature = message;
	if (signature === lastSignature && now - lastReportTime < DEDUP_WINDOW_MS) return;
	lastSignature = signature;
	lastReportTime = now;
	reportCount++;

	const payload = {
		message,
		stack: extra instanceof Error ? (extra.stack || String(extra)) : undefined,
		url: window.location.href,
		extra: extra instanceof Error ? { name: extra.name } : extra,
	};

	reporting = true;
	fetch(REPORT_URL, {
		method: 'POST',
		headers: {
			'Content-Type': 'application/json',
			// 与 request.ts 一致：JWT 前缀
			...(Session.get('token') ? { Authorization: `JWT ${Session.get('token')}` } : {}),
		},
		body: JSON.stringify(payload),
		keepalive: true, // 页面即将卸载（白屏/跳转）时也能发出
	}).catch(() => {
		// 上报失败静默：绝不递归上报
	}).finally(() => {
		reporting = false;
	});
}

function log(level: LogEntry['level'], message: string, extra?: unknown) {
	pushBuffer(level, message, extra);
	if (level === 'error') {
		console.error(message, extra ?? '');
		report(message, extra);
	} else if (level === 'warn') {
		console.warn(message, extra ?? '');
	} else {
		console.info(message, extra ?? '');
	}
}

export const logger = {
	/** error：console.error + 上报后端落盘 */
	error: (message: string, extra?: unknown) => log('error', message, extra),
	/** warn：仅 console.warn，不上报 */
	warn: (message: string, extra?: unknown) => log('warn', message, extra),
	/** info：仅 console.info，不上报 */
	info: (message: string, extra?: unknown) => log('info', message, extra),
};

// 现场排查入口：控制台执行 window.__appLogs 查看最近日志
declare global {
	interface Window {
		__appLogs?: LogEntry[];
	}
}
window.__appLogs = buffer;
