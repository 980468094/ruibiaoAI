import * as api from './api';
import { useRouter } from 'vue-router'
import { UserPageQuery, AddReq, DelReq, EditReq, CrudExpose, CrudOptions, CreateCrudOptionsProps, CreateCrudOptionsRet } from '@fast-crud/fast-crud';
import {auth} from '/@/utils/authFunction'
import { documentInfo } from '/@/stores/documentSetInfo'
import { ElMessage, ElMessageBox } from 'element-plus';
import { Session } from '/@/utils/storage';

export const createCrudOptions = function ({ crudExpose }: CreateCrudOptionsProps): CreateCrudOptionsRet {
  const documentInfoStore = documentInfo()
  const pageRequest = async (query: UserPageQuery) => {
    // 匿名浏览不请求鉴权列表：返回空列表，避免匿名请求 code4000 产生未处理拒绝；登录提示由页内操作门控引导
    if (!Session.get('token')) return { code: 2000, data: [], total: 0, msg: 'success' };
    const l = await api.GetList(query)
    l.data.forEach((item:any)=>{
      item.status = item.task_status == 3 ? '已完成' : '未完成' 
    })
    return l;
  };
  const editRequest = async ({ form, row }: EditReq) => {
    form.id = row.id;
    return await api.UpdateObj(form);
  };
  const delRequest = async ({ row }: DelReq) => {
    return await api.DelObj(row.id);
  };
  const addRequest = async ({ form }: AddReq) => {
    return await api.AddObj(form);
  };
  let router = useRouter()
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
        addRequest,
        editRequest,
        delRequest,
      },
  
       rowHandle: {
          //固定右侧
        fixed: 'right',
        width: 200,
        buttons: {
            permission: {
                type: 'text',
                text: '编辑',
                show: auth('documentSet:Update'),
                // tooltip: {
                //     placement: 'top',
                //     content: '权限配置',
                // },
                click: (context: any): void => {
                    const {row} = context;
                    documentInfoStore.task_id = row.id
                    // 标书类型：用于目录模式区分商务标/技术标节点
                    if (row.bid_type != null) {
                      documentInfoStore.bid_type = Number(row.bid_type);
                    }
                    // documentInfoStore.task_name = row.bid_name

                    // task_name 必须编码：标书名含 ? # & 等字符时会截断/污染 query，导致 id、step 解析异常
                    router.push(`/home?id=${row.id}&step=${row.task_status}&task_name=${encodeURIComponent(row.bid_name ?? '')}`)
                  //  handleDrawerOpen(row);
                },
            },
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
        bid_name: {
          title: '任务名称',
          column: {
            show: true,
             minWidth: 120,
          },
          search: {
            show: true,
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
        write_words: {
          title: '页数',
          search: {
            show: false,
          },
          type: 'input',
          column:{
            minWidth: 60,
          },
        },
        status: {
          title: '状态',
          search: {
            disabled: true,
          },
          column:{
            show: true,
            minWidth: 60,
          },
          form: {
            disabled: false,
          },
        },
          create_datetime: {
          title: '创建时间',
          column: {
            show: true,
             minWidth: 180,
          },
        },
        update_datetime: {
          title: '更新时间',
           column: {
            show: true,
             minWidth: 180,
          },
        },
      },
    },
  };
};
