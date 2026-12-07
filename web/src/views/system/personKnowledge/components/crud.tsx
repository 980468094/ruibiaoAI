import { UserPageQuery, AddReq, DelReq, EditReq, CrudExpose, CrudOptions, CreateCrudOptionsProps, CreateCrudOptionsRet } from '@fast-crud/fast-crud';
import * as api from './api';
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { auth } from '/@/utils/authFunction';
import { Session } from '/@/utils/storage';

export const createCrudOptions = function ({ crudExpose }: CreateCrudOptionsProps, poller?: { startPolling: () => void; stopPolling: () => void }): CreateCrudOptionsRet {
	const  router = useRouter()
	
	const pageRequest = async (query: UserPageQuery) => {
		// 匿名浏览不请求鉴权列表：返回空列表，避免匿名请求 code4000 产生未处理拒绝
		if (!Session.get('token')) return { code: 2000, data: [], total: 0, msg: 'success' };
		// 调用GetList接口，传递正确的参数
		return await api.GetList(query,router.currentRoute.value.query.id);
	};
	const delRequest = async ({ row }: DelReq) => {
		// 注意：API定义的DelObj只接受一个参数，但这里传了两个，需要修正
		return await api.DelObj(router.currentRoute.value.query.id,row.id);
	};
	// 重新解析请求在途的文档 id：确认框关闭后请求仍在飞，连点会重复提交解析任务
	const reparsingIds = new Set<any>();
	return {
		crudOptions: {
			actionbar: {
				buttons: {
					add: {
						show: false,
					},
				},
			},
			request: {
				pageRequest,
				delRequest,
			},
			rowHandle: {
				//固定右侧
				fixed: 'right',
				width: 200,
				show:true,
				buttons: {
						view: {
							show: false,
						},
						// remove: {
						// 	show: auth('per-documents:Delete'),
						// 	// iconRight: '删除',
						// 	type: 'text',
						// },
						reparse: {
							show: auth('per-documents:Reparse'),
							text: '重新解析',
							type: 'text',
							click: async ({ row }) => {
								// 如果状态是解析成功，提示"该文件已解析成功。"且不需要调用接口
								if (row.parse_status === '解析成功') {
									ElMessage({
										type: 'info',
										message: '该文件已解析成功。'
									});
									return;
								}
								// 解析进行中不允许重复触发，避免同一文档并发多个解析任务
								const status = row.parse_status || '';
								if (status.includes('处理中') || status.includes('%')) {
									ElMessage({
										type: 'info',
										message: '该文件正在解析中，请等待解析完成'
									});
									return;
								}
								if (reparsingIds.has(row.id)) return;
								
								ElMessageBox.confirm(
									'确定要重新解析该文件吗？',
									'重新解析确认',
									{
										confirmButtonText: '确定',
										cancelButtonText: '取消',
										type: 'warning'
									}
								).then(async () => {
									reparsingIds.add(row.id);
									try {
										const res = await api.ReparseFile(router.currentRoute.value.query.id, row.id);
										if (res.code === 2000) {
											ElMessage({
												type: 'success',
												message: '重新解析成功，正在处理中，请稍后查看结果'
											});
											// 刷新列表以更新状态，并启动轮询实时刷新解析进度
											crudExpose.doRefresh();
											poller?.startPolling();
										} else {
											ElMessage({
												type: 'error',
												message: res.msg || '重新解析失败，请重试'
											});
										}
									} catch (error) {
										console.error('重新解析失败:', error);
										ElMessage({
											type: 'error',
											message: '重新解析失败，请重试'
										});
									} finally {
										reparsingIds.delete(row.id);
									}
								}).catch(() => {
									// 用户取消操作
								});
							}
						}
					},
			},
			columns: {
				_index: {
					title: '序号',
					form: { show: false },
					column: {
						//type: 'index',
						align: 'center',
						width: '70px',
						columnSetDisabled: true, //禁止在列设置中选择
						formatter: (context) => {
							//计算序号,你可以自定义计算规则，此处为翻页累加
							let index = context.index ?? 1;
							let pagination = crudExpose!.crudBinding.value.pagination;
							return ((pagination!.currentPage ?? 1) - 1) * pagination!.pageSize + index + 1;
						},
					},
				},
				search: {
					title: '关键词',
					column: {
						show: false,
					},
					search: {
						show: false,
						component: {
							props: {
								clearable: true,
							},
							placeholder: '请输入关键词',
						},
					},
					form: {
						show: false,
						component: {
							props: {
								clearable: true,
							},
						},
					},
				},
				file_name: {
					title: '文件名称',
					search: {
						show: true,
					},
					type: 'input',
					column:{
						minWidth: 80,
					},
					form: {
						component: {
							placeholder: '请输入文件名称',
						},
					},
				},
				// file_url: {
				// 	title: '文件地址',
				// 	// type: 'file-uploader',
				// 	search: {
				// 		disabled: true,
				// 	},
				// 	column:{
				// 		minWidth: 200,
				// 	},
				// 	form: {
				// 		disabled: false,
				// 	},
				// },
				file_size: {
					title: '文件大小',
					search: {
						disabled: true,
					},
					column:{
						width: '100px', // 使用固定宽度而不是最小宽度
					},
					form: {
						disabled: false,
					},
				},
				parse_status: {
					title: '文档状态',
					search: {
						disabled: true,
					},
					column:{
						width: '170px',
						escape: false,
						formatter: (context) => {
							const row = context.row as any;
							const value = (context.value as string) || '';
							// 从状态字符串解析历史百分比（兼容旧数据）
							const parseProgressFromStatus = (s: string): number => {
								const m = s.match(/(\d+)\s*%/);
								return m ? Math.min(100, Math.max(0, parseInt(m[1], 10))) : 0;
							};
							const raw = Number(row?.parse_progress ?? 0);
							const progress = raw > 0 ? Math.min(100, Math.max(0, raw)) : parseProgressFromStatus(value);
							// 终态：解析成功
							if (value === '解析成功') {
								return <span class="status-tag status-success">解析成功</span>;
							}
							// 终态：失败/超时/错误
							if (value.includes('失败') || value.includes('超时') || value.includes('错误')) {
								return <span class="status-tag status-fail">{value}</span>;
							}
							// 处理中：进度条 + 百分比
							if (value.includes('处理中') || value.includes('%') || (progress > 0 && progress < 100)) {
								return (
									<span style="display:inline-flex;align-items:center;gap:6px;">
										<el-progress percentage={progress} strokeWidth={8} showText={false} style="width:70px;" />
										<span class="status-tag status-processing" style="white-space:nowrap;">{progress}%</span>
									</span>
								);
							}
							// 待解析状态
							return <span class="status-tag status-pending">{value || '待解析'}</span>;
						}
					},
					form: {
						disabled: false,
					},
				},
				update_datetime: {
					title: '上传时间',
					search: {
						disabled: true,
					},
					column:{
						minWidth: 150,
						show: true, // 明确设置为显示
						formatter: (context) => {
							// 如果有时间数据则格式化显示，否则显示空字符串
							if (context.value) {
								// 尝试解析和格式化日期
								const date = new Date(context.value);
								if (!isNaN(date.getTime())) {
									return date.toLocaleString('zh-CN', {
										year: 'numeric',
										month: '2-digit',
										day: '2-digit',
										hour: '2-digit',
										minute: '2-digit',
										second: '2-digit'
									});
								}
							}
							return context.value || '';
						}
					},
					form: {
						disabled: false,
					},
				},
			},
		},
	};
};
