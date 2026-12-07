import { Session } from '/@/utils/storage';
// services/sseFetchService.ts
export class SSEFetchService {
	private url: string = '';
	private isConnected: boolean = false;
	private reader: ReadableStreamDefaultReader | null = null;
	private reconnectInterval: number = 3000;
	private reconnectTimer: NodeJS.Timeout | null = null;
	private listeners: Record<string, ((...args: any[]) => void)[]> = {};
	private partialMessage: string = '';
	private receiveTimeout: number = 30000000; // 30秒接收超时
	private receiveTimer: NodeJS.Timeout | null = null;
	private method: string = 'GET';
	// 连接SSE（支持自定义请求头）
	async connect(
		url: string,
		options: {
			headers?: Record<string, string>;
			reconnectInterval?: number;
		} = {},
		method?: string
	) {
		this.url = url;
		this.method = method ? method : 'GET';
		this.isConnected = true;
		if (options.reconnectInterval) {
			this.reconnectInterval = options.reconnectInterval;
		}

		// 清除之前的重连计时器和接收超时计时器
		if (this.reconnectTimer) {
			clearTimeout(this.reconnectTimer);
		}
		if (this.receiveTimer) {
			clearTimeout(this.receiveTimer);
		}
		const myHeaders = new Headers();
		myHeaders.append('Authorization', 'JWT ' + Session.get('token'));
		myHeaders.append('Content-Type', 'application/json'); // 补充常见内容类型，可根据接口需求调整
		const requestOptions = {
			method: this.method,
			headers: myHeaders,
			redirect: 'follow',
			mode: 'cors', // 允许跨域（若前端与后端不在同一域名/端口，需后端配合配置CORS）
		};

		fetch(url, requestOptions as RequestInit)
			.then((response) => this.handleResponse(response))
			.catch((error) => this.handleError(error));
	}

	// 处理服务器响应
	private async handleResponse(response: Response) {
		if (!response.ok) {
			throw new Error(`SSE连接失败: ${response.status} ${response.statusText}`);
		}

		// // 检查响应类型是否正确
		if (!response.headers.get('Content-Type')?.includes('text/event-stream')) {
			this.trigger('error', new Error('服务器未返回text/event-stream类型'));
			// throw new Error('服务器未返回text/event-stream类型');
		}

		this.trigger('open');

		const reader = response.body?.getReader();
		if (!reader) {
			throw new Error('服务器响应不支持流式传输');
		}
		this.reader = reader;
		// 逐块读取SSE数据
		const decoder = new TextDecoder();

		// 确保在连接恢复时不会丢失之前累积的部分消息

		// 设置接收超时计时器
		this.setupReceiveTimeout();
		try {
			while (this.isConnected) {
				const { done, value } = await reader.read();
				if (done) {
					// 处理流结束前残留的部分消息
					if (this.partialMessage.trim()) {
						this.parseSSEData('\n\n');
					}
					// 正常结束必由消费方收到 complete 后主动 close()（isConnected=false）。
					// 仍处于连接态却读到流结束，说明服务端中途断流（重启/代理断开），
					// 必须按错误通知消费方复位 loading，否则页面永久卡在加载态
					if (this.isConnected) {
						this.handleError(new Error('解析连接中断（服务端关闭了连接），请重试'));
						return;
					}
					break;
				}

				// 重置接收超时计时器
				this.resetReceiveTimeout();

				// 解析SSE格式（data: ...\n\n）
				const chunk = decoder.decode(value, { stream: true });
				this.parseSSEData(chunk);
			}
		} catch (error) {
			// 读取中途网络异常（连接被重置等）同样要通知消费方，不能静默吞掉
			if (this.isConnected) {
				this.handleError(error instanceof Error ? error : new Error(String(error)));
			}
		}
	}

	// 用于累积不完整的SSE消息块（已在类顶部定义）

	// 设置接收超时计时器
	private setupReceiveTimeout() {
		// 清除之前的计时器
		if (this.receiveTimer) {
			clearTimeout(this.receiveTimer);
		}

		// 设置新的超时计时器
		this.receiveTimer = setTimeout(() => {
			console.warn('SSE接收超时，准备重连...');
			// 触发超时事件
			this.trigger('timeout');
			// 重新连接，但保留partialMessage以确保不丢失数据
			this.reconnectWithPreservedData();
		}, this.receiveTimeout);
	}

	// 重置接收超时计时器
	private resetReceiveTimeout() {
		this.setupReceiveTimeout();
	}

	// 重连但保留部分消息数据
	private reconnectWithPreservedData() {
		if (this.isConnected && this.partialMessage) {
			// 重新连接会保留partialMessage
			this.close();
			this.connect(this.url);
		}
	}

	// 解析SSE格式数据，处理长文件不会被截断
	private parseSSEData(data: string) {
		try {
			// 将新数据添加到之前的不完整消息中
			let accumulatedData = this.partialMessage + data;

			// SSE格式要求：每行以data:开头，空行分隔消息
			// 增强版：支持不同形式的换行符分割
			const messages = accumulatedData.split(/\r?\n\r?\n/);

			// 检查是否有不完整的消息块（最后一个消息可能不完整）
			if (accumulatedData.match(/\r?\n\r?\n$/)) {
				// 所有消息都是完整的
				this.partialMessage = '';
			} else {
				// 最后一个消息不完整，保存起来等待下次数据
				this.partialMessage = messages.pop() || '';

				// 智能处理：如果当前分割后最后一条消息为空，但累计数据不为空，可能是分割边界问题
				if (!this.partialMessage && accumulatedData.trim() && messages.length === 0) {
					// 这种情况可能是因为消息没有完整的结束标记，保留所有数据
					this.partialMessage = accumulatedData;
				}

				// 防止在网络波动时丢失数据，确保partialMessage不为空
				if (!this.partialMessage && messages.length > 0) {
					this.partialMessage = messages.pop() || '';
				}
			}

			// 处理所有完整的消息
			messages.forEach((msg) => {
				if (!msg.trim()) return;

				const lines = msg.split(/\r?\n/);
				let content = '';

				lines.forEach((line) => {
					// 处理以data:开头的行
					if (line.startsWith('data:')) {
						content += line.slice(5).trim() + '\n';
					} else if (line.startsWith(':')) {
						// 注释行，忽略
					} else if (line) {
						// 保留 event: 等其它行 —— 各消费组件依赖 event.data 含 "event: xxx"
						// 文本来识别事件类型（getSseEventName / includes('event: X')），
						// 不可在此剥离。
						content += line + '\n';
					}
				});

				// 移除最后一个换行符
				content = content.trim();

				if (content) {
					this.trigger('message', { data: content }); // 模拟EventSource的message事件
				}
			});
		} catch (error) {
			console.error('SSE数据解析错误:', error);
			// 发生错误时，保留当前的partialMessage，避免数据丢失
		}
	}

	// 错误处理与重连
	private handleError(error: Error) {
		console.error('SSE错误:', error);
		this.trigger('error', error);
		this.close();

		// 自动重连
		if (this.isConnected) {
			this.trigger('reconnecting');
			this.reconnectTimer = setTimeout(() => {
				this.connect(this.url);
			}, this.reconnectInterval);
		}
	}

	// 关闭连接
	close() {
		this.isConnected = false;
		if (this.reader) {
			this.reader.cancel();
			this.reader = null;
		}
		if (this.reconnectTimer) {
			clearTimeout(this.reconnectTimer);
			this.reconnectTimer = null;
		}
		if (this.receiveTimer) {
			clearTimeout(this.receiveTimer);
			this.receiveTimer = null;
		}
		this.trigger('close');
	}

	// 事件监听
	on(event: string, callback: (...args: any[]) => void) {
		if (!this.listeners[event]) {
			this.listeners[event] = [];
		}
		this.listeners[event].push(callback);
	}

	// 移除监听
	off(event: string, callback: (...args: any[]) => void) {
		if (this.listeners[event]) {
			this.listeners[event] = this.listeners[event].filter((l) => l !== callback);
		}
	}

	// 触发事件
	private trigger(event: string, ...args: any[]) {
		this.listeners[event]?.forEach((callback) => callback(...args));
	}
}

export const sseFetchService = new SSEFetchService();
