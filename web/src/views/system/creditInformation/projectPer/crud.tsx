import {CrudOptions, AddReq, DelReq, EditReq, dict, CrudExpose, compute} from '@fast-crud/fast-crud';
import * as api from './api';
import {dictionary} from '/@/utils/dictionary';
import {successMessage} from '../../../../utils/message';
import {auth} from '/@/utils/authFunction'
import { useRouter, useRoute } from 'vue-router'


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
    const router = useRouter()
    const route = useRoute()
    const l = {
        "1": "人员",
        "2": "授权代表",
        "3": "法人",
    }
    const x = {
        "1": "男",
        "2": "女",
        "3": "未知"
    }
    const enabledText = {
        true: "是",
        false: "否",
    }
    const pageRequest = async (query: any) => {
        const  res = await api.GetObj(route.query.id,query)
        if(res && res.data){
            res.data.forEach((item:any)=>{
                item.bidder_identityCN = l[item.bidder_identity as keyof typeof l] || '-'
                item.genderCN = x[item.gender as keyof typeof x] || '-'
                item.is_enabledCN = enabledText[String(item.is_enabled) as keyof typeof enabledText] || '-'
                item.times = item.valid_from + '-' + item.valid_to
            })
        }
        
        return res
    };
    const delRequest = async ({row}: DelReq) => {
        return await api.DelObj(row.id);
    };
    const editRequest = async ({row}: EditReq) => {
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
                show: true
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
                    //     show: auth('staff:Delete'),
                    // },
                    
                },
            },
            form: {
                col: {span: 24},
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
                search:{
                    title: '关键字',
                    type: 'text',
                    search: {show: true},
                    column: {
                        show:false,
                        minWidth: 120,
                        sortable: 'custom',
                    },
                },
                name: {
                    title: '姓名',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                    },
                    form: {
                        rules: [{required: true, message: '请输入姓名'}],
                        component: {
                            placeholder: '请输入姓名',
                        },
                    },
                },
                id_number: {
                    title: '身份证号',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 180,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [
                            {required: true, message: '请输入身份证号', trigger: 'blur'},
                            {min: 18, max: 18, message: '身份证号必须为18位', trigger: 'blur'},
                            {pattern: /^[1-9]\d{5}(18|19|20)\d{2}((0[1-9])|(1[0-2]))(([0-2][1-9])|10|20|30|31)\d{3}[0-9Xx]$/, message: '请输入有效的18位身份证号', trigger: 'blur'}
                        ],
                        component: {
                            placeholder: '请输入身份证号',
                        },
                    },
                },
                genderCN: {
                    title: '性别',
                    type: 'select',
                    search: {show: false},
                    column: {
                        minWidth: 80,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        component: {
                            placeholder: '请选择性别',
                            options: [
                                {label: '男', value: 'male'},
                                {label: '女', value: 'female'},
                                {label: '未知', value: 'unknown'}
                            ],
                            defaultValue: 'unknown'
                        },
                    },
                },
                title: {
                    title: '职称',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [{required: false, message: '请输入职称', trigger: 'blur'}],
                        component: {
                            placeholder: '请输入职称',
                        },
                    },
                },
                position: {
                    title: '职务',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [{required: false, message: '请输入职务', trigger: 'blur'}],
                        component: {
                            placeholder: '请输入职务',
                        },
                    },
                },
                phone: {
                    title: '联系方式',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [
                            {required: false, message: '请输入联系方式', trigger: 'blur'},
                            {pattern: /^1[3-9]\d{9}$/, message: '请输入有效的手机号码', trigger: 'blur'}
                        ],
                        component: {
                            placeholder: '请输入联系方式',
                        },
                    },
                },
                bidder_identityCN: {
                    title: '属性',
                    type: 'select',
                    search: {show: false},
                    column: {
                        minWidth: 80,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        component: {
                            placeholder: '请选择属性',
                            options: [
                                {label: '人员', value: '1'},
                                {label: '授权代表', value: '2'},
                                {label: '法人', value: '3'}
                            ],
                            defaultValue: '1'
                        },
                    },
                },
                id_expiry_start: {
                    title: '身份证有效期开始',
                    type: 'date',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                },
                id_expiry_end: {
                    title: '身份证有效期结束',
                    type: 'date',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                },
                social_security_start: {
                    title: '社保有效期开始',
                    type: 'date',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                },
                social_security_end: {
                    title: '社保有效期结束',
                    type: 'date',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                },
                is_enabledCN: {
                    title: '是否可用',
                    type: 'select',
                    search: {show: false},
                    column: {
                        minWidth: 80,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [{required: true, message: '请选择是否可用', trigger: 'blur'}],
                        component: {
                            placeholder: '请选择状态',
                            options: [
                                {label: '是', value: 'true'},
                                {label: '否', value: 'false'}
                            ],
                            defaultValue: 'true'
                        },
                    },
                },
                is_enabled: {
                    title: '是否启用',
                    search: {show: false},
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
                }
                            
                
                
            },
        },
    };
};
