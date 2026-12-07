import { Session } from '/@/utils/storage';
// services/sseFetchService.ts

// 处理循环引用的函数
export function stringifyWithoutCircular(obj: any, replacer?: (key: string, value: any) => any) {
  const seen = new WeakSet();
  return JSON.stringify(obj, (key, value) => {
    // 如果有自定义替换器，先应用它
    if (replacer) {
      value = replacer(key, value);
    }
    
    // 处理循环引用
    if (value !== null && typeof value === 'object') {
      if (seen.has(value)) {
        return undefined; // 跳过已见过的对象，避免循环引用
      }
      seen.add(value);
    }
    return value;
  });
}

/**
 * SSE 建连阶段的 HTTP 错误（后端在写入流之前返回 JSON，如 401 未登录、402 额度不足）
 * 携带 status / bizCode，便于业务层区分「需重新登录」「需购买套餐」等确定性失败
 */
export class SSEHttpError extends Error {
  status: number;
  code?: number;
  bizCode?: string;
  data?: any;

  constructor(message: string, status: number, payload?: any) {
    super(message);
    this.name = 'SSEHttpError';
    this.status = status;
    this.code = payload && payload.code;
    this.bizCode = (payload && payload.data && payload.data.biz_code) || (payload && payload.biz_code);
    this.data = (payload && payload.data) || payload;
  }
}

// 确定性错误状态码：重试也不会成功，禁止自动重连，避免死循环
const FATAL_HTTP_STATUS = [400, 401, 402, 403, 404, 409, 422];

export class SSEPostClient {
  private url: string = '';
  private isConnected: boolean = false;
  private reader: ReadableStreamDefaultReader | null = null;
  private reconnectInterval: number = 3000;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private listeners: Record<string, ((...args: any[]) => void)[]> = {};
  private partialMessage: string = '';
  private receiveTimeout: number = 30000000; // 30秒接收超时
  private receiveTimer: NodeJS.Timeout | null = null;
  private postData: any;
  private options: {
    headers?: Record<string, string>;
    reconnectInterval?: number;
  } = {};
  // 连接SSE（支持自定义请求头）
  async connect (url: string,options: {
    headers?: Record<string, string>;
    reconnectInterval?: number;
  } = {},postData:any) {
    this.url = url;
    this.postData = postData;
    this.options = options;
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
    myHeaders.append("Authorization",  'JWT ' + Session.get('token'));
    myHeaders.append("Content-Type", "application/json"); // 补充常见内容类型，可根据接口需求调整
   // 使用自定义的stringifyWithoutCircular函数处理可能包含循环引用的对象
   const requestOptions = {
                    method: "POST",
                    headers: myHeaders,
                    body: stringifyWithoutCircular(this.postData),
                    redirect: 'follow',
                    mode: 'cors' // 允许跨域（若前端与后端不在同一域名/端口，需后端配合配置CORS）
                };
                
    fetch(url, requestOptions as RequestInit)
      .then(response => this.handleResponse(response))
      .catch(error => this.handleError(error));
  }

  // 读取非 2xx 响应体（后端约定返回 JSON：{ code, msg, data }）
  private async readErrorPayload(response: Response): Promise<any> {
    try {
      const text = await response.text();
      if (!text) return null;
      try {
        return JSON.parse(text);
      } catch (e) {
        return { msg: text.slice(0, 200) };
      }
    } catch (e) {
      return null;
    }
  }

  // 处理服务器响应
  private async handleResponse(response: Response) {
    if (!response.ok) {
      const payload = await this.readErrorPayload(response);
      const message = (payload && (payload.msg || payload.message)) || `SSE连接失败: ${response.status} ${response.statusText}`;
      throw new SSEHttpError(message, response.status, payload);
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
    while (this.isConnected) {
      const { done, value } = await reader.read();
      if (done) break;

      // 重置接收超时计时器
      this.resetReceiveTimeout();

			// 解析SSE格式（data: ...\n\n）
			const chunk = decoder.decode(value, { stream: true });
			this.parseSSEData(chunk);
		}
		// 流式响应结束（正常 EOF 或服务端中断）。前端据此判断是否被服务端提前断开
		this.trigger('end');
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
  
  // 解析SSE格式数据，正确解析event类型和data内容
  private parseSSEData(data: string) {
    try {
      // 将新数据添加到之前的不完整消息中
      let accumulatedData = this.partialMessage + data;

      // SSE格式：事件由空行分隔，每行以 field:value 格式
      // 支持 event: 和 data: 字段
      const messages = accumulatedData.split(/\r?\n\r?\n/);

			// 检查最后一个消息是否完整（是否以空行结束）
			if (accumulatedData.match(/\r?\n\r?\n$/)) {
				this.partialMessage = '';
			} else {
				this.partialMessage = messages.pop() || '';
				if (!this.partialMessage && accumulatedData.trim() && messages.length === 0) {
					this.partialMessage = accumulatedData;
				}
			}

			// 处理所有完整的消息
			messages.forEach((msg) => {
				if (!msg.trim()) return;

				const lines = msg.split(/\r?\n/);
				let eventType = 'message'; // 默认事件类型
				let dataContent = '';
				let idValue = '';

				lines.forEach((line) => {
					if (line.startsWith('event:')) {
						// 解析事件类型
						eventType = line.slice(6).trim();
					} else if (line.startsWith('data:')) {
						// 解析数据内容
						dataContent += line.slice(5) + '\n';
					} else if (line.startsWith('id:')) {
						// 解析事件ID
						idValue = line.slice(3).trim();
					} else if (line.startsWith(':')) {
						// 注释行，忽略
					} else if (line) {
						// 其他行（向后兼容：旧格式会将event类型混在data中）
						dataContent += line + '\n';
					}
				});

				// 移除末尾换行符
				dataContent = dataContent.trim();

				if (dataContent || eventType) {
					// ===== 向后兼容：message 事件保留旧格式（event: prefix + data） =====
					// 旧前端代码通过 event.data.includes('question_starting') 判断事件类型
					const legacyData = eventType && eventType !== 'message' ? `event: ${eventType}\n${dataContent}` : dataContent;

					const legacyEventObj: any = { data: legacyData };
					if (idValue) {
						legacyEventObj.lastEventId = idValue;
					}
					this.trigger('message', legacyEventObj);

					// ===== 新格式：命名事件携带干净的 JSON data =====
					if (eventType && eventType !== 'message') {
						const typedEventObj: any = { data: dataContent };
						if (idValue) {
							typedEventObj.lastEventId = idValue;
						}
						this.trigger(eventType, typedEventObj);
					}
				}
			});
		} catch (error) {
			console.error('SSE数据解析错误:', error);
		}
	}

	// 错误处理与重连
	private handleError(error: Error) {
		// 增强错误日志，特别是对ERR_INCOMPLETE_CHUNKED_ENCODING的处理
		console.error('SSE错误:', error);

		const httpError = error as SSEHttpError;
		const isFatal = !!httpError.status && FATAL_HTTP_STATUS.includes(httpError.status);

		// 402：额度不足，单独抛事件，业务侧引导去购买套餐
		if (httpError.status === 402) {
			this.trigger('billing_required', error);
		}
		if (httpError.status) {
			this.trigger('http_error', error);
		}

		// 特别处理ERR_INCOMPLETE_CHUNKED_ENCODING错误
		if (error.message && error.message.includes('ERR_INCOMPLETE_CHUNKED_ENCODING')) {
			console.warn('检测到不完整的分块编码响应，这通常是由于服务器过早关闭连接造成的');
		}

		this.trigger('error', error);
		this.close();

		// 自动重连 - 确保重连时传递原始的options和postData参数
		// 4xx 确定性错误（未登录/额度不足/无权限）重连也不会成功，直接终止
		if (!isFatal && this.isConnected) {
			this.trigger('reconnecting');
			this.reconnectTimer = setTimeout(() => {
				this.connect(this.url, this.options, this.postData);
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

    