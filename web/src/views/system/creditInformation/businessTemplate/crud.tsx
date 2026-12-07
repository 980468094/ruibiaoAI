import { CrudOptions, AddReq, DelReq, EditReq, CreateCrudOptionsProps, CreateCrudOptionsRet } from '@fast-crud/fast-crud';
import * as api from './api';
import TiptapField from './TiptapField.vue';
import { useRoute } from 'vue-router';

// 模板 node_type 词表(与后端 BusinessTemplate.node_type choices 一致)
export const NODE_TYPE_OPTIONS = [
	{ value: 'qualification', label: '资质' },
	{ value: 'performance', label: '业绩' },
	{ value: 'personnel', label: '人员' },
	{ value: 'technical', label: '技术方案' },
	{ value: 'business', label: '商务' },
	{ value: 'management', label: '项目管理' },
	{ value: 'other', label: '其他' },
];

export const NODE_TYPE_LABELS: Record<string, string> = Object.fromEntries(NODE_TYPE_OPTIONS.map((o) => [o.value, o.label]));

export const NODE_TYPE_TAG_TYPE: Record<string, string> = {
	qualification: 'primary',
	performance: 'success',
	personnel: 'warning',
	technical: 'info',
	business: '',
	management: 'danger',
	other: 'info',
};

export const createCrudOptions = function ({ crudExpose }: CreateCrudOptionsProps): CreateCrudOptionsRet {
	const route = useRoute();
	// 本页 crud 对话框由资信库详情页(query.id=资信库id)承载，
	// 新增/编辑表单无 library 输入项，提交时必须注入所属资信库id，否则后端报"缺少 library"
	const currentLibrary = () => route.query.id;
	const pageRequest = async (query: any) => {
		return await api.GetList(query);
	};
	const editRequest = async ({ form, row }: EditReq) => {
		if (row.id) {
			form.id = row.id;
		}
		form.library = currentLibrary();
		return await api.UpdateObj(form);
	};
	const delRequest = async ({ row }: DelReq) => {
		return await api.DelObj(row.id);
	};
	const addRequest = async ({ form }: AddReq) => {
		form.library = currentLibrary();
		return await api.AddObj(form);
	};

	return {
		crudOptions: {
			request: {
				pageRequest,
				addRequest,
				editRequest,
				delRequest,
				// 列表接口不含 content（性能考虑），预览(view)按钮需单独拉详情获取完整内容；
				// api 返回 { code, data, msg }，fast-crud 直接拿返回值当表单初始数据，需解包到 data
				infoRequest: async ({ row }) => {
					const res = await api.GetObj(row.id);
					return res?.data ?? res;
				},
			},
			actionbar: {
				buttons: {
					add: {
						show: true,
					},
				},
			},
			rowHandle: {
				fixed: 'right',
				width: 200,
				buttons: {
					view: {
						show: true,
						type: 'text',
						order: 1,
					},
					edit: {
						show: true,
						type: 'text',
						order: 2,
					},
					remove: {
						show: true,
						type: 'text',
						order: 3,
					},
				},
			},
			form: {
				col: { span: 24 },
				labelWidth: '100px',
				wrapper: {
					is: 'el-dialog',
					width: '900px',
					// 隐藏 fast-crud 表单弹窗底部默认的 复制/粘贴/重置 按钮
					buttons: {
						copy: { show: false },
						paste: { show: false },
						reset: { show: false },
					},
				},
			},
			table: {
				rowKey: 'id',
			},
			columns: {
				$checked: {
					title: '选择',
					form: { show: false },
					column: {
						type: 'selection',
						align: 'center',
						width: '40px',
						columnSetDisabled: true,
					},
				},
				name: {
					title: '模板名称',
					type: 'input',
					search: { show: true },
					column: {
						minWidth: 200,
						sortable: 'custom',
					},
					form: {
						col: { span: 24 },
						rules: [{ required: true, message: '模板名称必填' }],
						component: {
							placeholder: '请输入模板名称',
						},
					},
				},
				node_type: {
					title: '模板类型',
					type: 'select',
					search: {
						show: true,
						component: {
							name: 'el-select',
							props: { clearable: true, placeholder: '全部类型' },
						},
					},
					column: {
						minWidth: 110,
						align: 'center',
						component: {
							name: 'el-tag',
							props: (row: any) => ({
								type: NODE_TYPE_TAG_TYPE[row.node_type] || 'info',
								effect: 'light',
							}),
						},
						formatter: (row: any) => NODE_TYPE_LABELS[row.node_type] || '未分类',
					},
					form: {
						col: { span: 12 },
						component: {
							name: 'el-select',
							props: { clearable: true, placeholder: '请选择类型' },
							options: NODE_TYPE_OPTIONS,
						},
						required: false,
					},
					dict: {
						value: 'value',
						label: 'label',
						data: NODE_TYPE_OPTIONS,
					},
				},
				description: {
					title: '模板描述',
					type: 'textarea',
					search: { show: true },
					column: {
						minWidth: 300,
					},
					form: {
						col: { span: 24 },
						component: {
							placeholder: '请输入模板描述',
							rows: 3,
						},
					},
				},
				content: {
					title: '模板内容',
					type: 'text',
					column: { show: false },
					form: {
						col: { span: 24 },
						component: {
							name: TiptapField,
						},
					},
				},
				library_name: {
					title: '所属资信库',
					type: 'text',
					column: {
						minWidth: 150,
					},
					form: { show: false },
				},
				file_name: {
					title: '模板文件',
					type: 'text',
					column: {
						minWidth: 200,
					},
					form: { show: false },
				},
				creator_name: {
					title: '创建人',
					type: 'text',
					column: {
						minWidth: 120,
					},
					form: { show: false },
				},
				create_datetime: {
					title: '创建时间',
					type: 'datetime',
					column: {
						minWidth: 180,
						component: { name: 'fs-date-format', format: 'YYYY-MM-DD HH:mm:ss' },
					},
					form: { show: false },
				},
			},
		},
	};
};
