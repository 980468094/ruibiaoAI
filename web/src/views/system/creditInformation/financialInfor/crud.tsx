import { CrudOptions, AddReq, DelReq, EditReq, dict, CrudExpose, compute } from '@fast-crud/fast-crud';
import * as api from './api';
import { dictionary } from '/@/utils/dictionary';
import { successMessage } from '../../../../utils/message';
import { auth } from '/@/utils/authFunction';
import { useRouter, useRoute } from 'vue-router';

interface CreateCrudOptionsTypes {
	output: any;
	crudOptions: CrudOptions;
}

//此处为crudOptions配置
export const createCrudOptions = function ({
	crudExpose,
	rolePermission,
	handleDrawerOpen,
}: {
	crudExpose: CrudExpose;
	rolePermission: any;
	handleDrawerOpen: Function;
}): CreateCrudOptionsTypes {
	const router = useRouter();
	const route = useRoute();
	const l = {
		'1': '审计报告',
		'2': '资产负债表',
		'3': '利润表',
		'4': '现金流量表',
		'5': '纳税',
		'6': '其他',
	};
	const pageRequest = async (query: any) => {
		const res = await api.GetObj(route.query.id, query);
		if (res && res.data) {
			res.data.forEach((item: any) => {
				item.file_type1 = l[item.file_type as keyof typeof l] || '-';
				item.times = item.validity_start + '-' + item.validity_end;
			});
		}

		return res;
	};
	const delRequest = async ({ row }: DelReq) => {
		return await api.DelObj(row.id);
	};
	const editRequest = async ({ row }: EditReq) => {
		return await api.Rename(row, row.id);
	};

	//权限判定

	// @ts-ignore
	// @ts-ignore
	return {
		crudOptions: {
			request: {
				pageRequest,
				delRequest,
				editRequest,
			},
			pagination: {
				show: true,
			},
			actionbar: {
				// buttons: {
				//     add: {
				//         show: auth('role:Create')
				//     }
				// }
			},
			rowHandle: {
				//固定右侧
				fixed: 'right',
				width: 200,
				buttons: {
					view: {
						show: false,
					},
					edit: {
						show: false,
					},
					// remove: {
					//     show: auth('finances:Delete'),
					// },
				},
			},
			form: {
				col: { span: 24 },
				labelWidth: '100px',
				wrapper: {
					is: 'el-dialog',
					width: '600px',
				},
			},
			columns: {
				_index: {
					title: '序号',
					column: {
						type: 'index',
						align: 'center',
						width: '70px',
						columnSetDisabled: true, //禁止在列设置中选择
					},
					wrapper: {
						is: 'el-dialog',
						width: '600px',
					},
				},
				search: {
					title: '关键字',
					type: 'text',
					search: { show: true },
					column: {
						show: false,
						minWidth: 120,
						sortable: 'custom',
					},
				},
				file_name: {
					title: '文件名称',
					type: 'text',
					search: { show: false },
					column: {
						minWidth: 120,
						sortable: 'custom',
					},
					form: {
						rules: [{ required: true, message: '请输入证书名称' }],
						component: {
							placeholder: '请输入证书名称',
						},
					},
				},
				certificate_no: {
					title: '文件编号',
					type: 'text',
					search: { show: false },
					column: {
						minWidth: 120,
						sortable: 'custom',
						columnSetDisabled: true,
					},
					form: {
						component: {
							placeholder: '请输入文件编号',
						},
					},
				},

				file_type1: {
					title: '文件类型',
					type: 'text',
					search: { show: false },
					column: {
						minWidth: 120,
						sortable: 'custom',
						columnSetDisabled: true,
					},
				},
				times: {
					title: '证书有效日期',
					type: 'text',
					search: { show: false },
					column: {
						minWidth: 200,
						sortable: 'custom',
						columnSetDisabled: true,
					},
				},
				is_enabled: {
					title: '是否启用',
					search: { show: false },
					type: 'dict-radio',
					column: {
						minWidth: 100,
						align: 'center',
						component: {
							name: 'fs-dict-switch',
							activeText: '',
							inactiveText: '',
							style: '--el-switch-on-color: var(--el-color-primary); --el-switch-off-color: #dcdfe6',
							onChange: compute((context: any) => {
								return () => {
									const row = { ...context.row };
									if (row.file_list && row.file_list.id) {
										row.file_list = row.file_list.id;
									}
									editRequest({ row }).then((res: any) => {
										successMessage('修改成功');
									});
								};
							}),
						},
					},
					form: {
						show: true,
					},
					dict: dict({
						data: dictionary('button_status_bool'),
					}),
				},
			},
		},
	};
};
