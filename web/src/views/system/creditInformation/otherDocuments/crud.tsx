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
        "valid": "有效",
        "expired": "过期",
        "revoked":"吊销",
    }
    const pageRequest = async (query: any) => {
        const  res = await api.GetObj(route.query.id,query)
        if(res && res.data){
            res.data.forEach((item:any)=>{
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
                    //     show: auth('others:Delete'),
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
                title: {
                    title: '证书名称',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                    },
                    form: {
                        rules: [{required: true, message: '请输入证书名称'}],
                        component: {
                            placeholder: '请输入证书名称',
                        },
                    },
                },
                number: {
                    title: '材料编号',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    },
                    form: {
                        rules: [{required: true, message: '请输入材料编号'}],
                        component: {
                            placeholder: '请输入材料编号',
                        },
                    },
                },

                o_type: {
                    title: '材料类型',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 120,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    }  
                },
                times: {
                    title: '证书有效日期',
                    type: 'text',
                    search: {show: false},
                    column: {
                        minWidth: 200,
                        sortable: 'custom',
                        columnSetDisabled: true,
                    }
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
                },
            },
        },
    };
};
