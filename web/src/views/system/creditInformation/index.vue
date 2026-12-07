<template>
	<fs-page>
		<el-row class="menu-el-row">
			<el-col :span="24">
				<div class="flex" style="justify-content: space-between;">
					<div>
						<div class="title">资信库</div>
						<div style="color: #333;">创建专属您的资信库，在标书中心引用资信库来编写标书</div>
					</div >
					<div><el-button type="primary" @click="add" v-if="auth('libraries:Create')">创建资信库</el-button></div>
				</div>
				<div class="flex zsk-content">
					<div v-for="(kk,i) in zskList" :key="i" class="zs-item" @click="goToList(kk)">
						<div class="zs-title">
							<el-tooltip
								v-if="kk.name.length > 30"
								:content="kk.name"
								placement="top"
								evidence-class="z-index-max"
							>
								<span>{{ kk.name.substring(0, 30) + '...' }}</span>
							</el-tooltip>
							<span v-else>{{ kk.name }}</span>
						</div>
						<div style="margin-bottom: 5px;">{{ kk.create_datetime }}</div>
						<div>{{ kk.description }}</div>
						<div style="position: absolute; bottom: 15px; right: 15px;">
							<el-button @click.stop="edit(kk,kk.id)" size="small" type="primary" v-if="auth('libraries:Create')">编辑</el-button>
							<el-button @click.stop="del(kk,kk.id)" size="small"  v-if="auth('libraries:Create')">删除</el-button>
						</div>
					</div>
				</div>
				<!-- 分页组件 -->
				<div class="pagination-container">
			<el-pagination
				v-model:current-page="currentPage"
				v-model:page-size="pageSize"
				:page-sizes="[12, 16, 60, 120]"
				layout="total, sizes, prev, pager, next, jumper"
				:total="totalCount"
				@size-change="handleSizeChange"
				@current-change="handleCurrentChange"
			/>
		</div>
		<el-dialog class="credit-edit-dialog" :append-to-body="false" v-model="isEdit" :title="title" width="480" @close="closeDialog">
			<p class="credit-subtitle">{{ currentId === 0 ? '请输入企业全称，系统将自动获取该企业的工商信息并填入企业信息中' : '可修改资信库名称与描述，库内已有材料不受影响' }}</p>
		  	<div >
				<el-form
					ref="ruleFormRef"
					:model="ruleForm"
					:rules="rules"
					class="credit-edit-form"
					status-icon
					label-position="top"
				>
					<el-form-item label="资信库名称（企业名称）" prop="name" >
						<el-input v-model="ruleForm.name" placeholder="请输入企业全称，如：某某科技有限公司" clearable />
					</el-form-item>
          <el-form-item label="资信库描述" >
						<el-input
							v-model="ruleForm.description"
							type="textarea"
							:rows="3"
							maxlength="200"
							show-word-limit
							placeholder="简要说明这个资信库的用途，例如：2024 年度投标专用"
						/>
					</el-form-item>
				</el-form>
		  	</div>
		  	<template #footer>
				<div class="credit-actions">
					<el-button @click="closeDialog()" :disabled="saving">取消</el-button>
					<el-button type="primary" @click="saveDialog()" :loading="saving">
					{{ saving ? '创建中...' : '保存' }}
					</el-button>
				</div>
		  	</template>
		</el-dialog>
		</el-col>
	</el-row>
</fs-page>
</template>

<script lang="ts" setup name="credit/libraries">
import { ref, reactive,inject, onMounted } from 'vue';
import {auth} from '/@/utils/authFunction'
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { GetList, Rename, DelObj,AddObj, AutoFillCompanyInfo } from './api';
import type { FormInstance, FormRules } from 'element-plus'
import { ElMessageBox,ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
const router = useRouter()
const zskList = ref([])
// 分页相关变量
const currentPage = ref(1)
const pageSize = ref(12)
const totalCount = ref(0)

// 获取资信库列表
const getlist = async function(){
 try {
    const res = await GetList({limit: pageSize.value, page: currentPage.value});
    zskList.value = res.data || [];
    // 假设接口返回total字段表示总条数，如果不是，请根据实际接口返回调整
    totalCount.value = res.total || 0;
  } catch (error) {
    console.error('获取资信库列表失败:', error);
    // 如果获取失败，显示错误提示
    ElMessage({
      type: 'error',
      message: '获取资信库列表失败',
    })
  }
}
// 页面初始化时调用GetList方法获取资信库列表
onMounted( () => {
	getlist()
});
const isEdit = ref(false)
const currentId = ref(0)
const currentData = ref({})

interface RuleForm {
  name: string
  description: string
}

const ruleFormRef = ref<FormInstance>()
let ruleForm = reactive<RuleForm>({
    name: '',
    description: ''
})
const rules = reactive<FormRules<RuleForm>>({
  name: [
    { required: true, message: '请输入企业名称', trigger: 'blur' },
  ]
})
const title = ref('创建资信库')
const add = function(){
	isEdit.value = true
	currentId.value = 0
	currentData.value = {}
	ruleForm.name = ''
	ruleForm.description = ''
	title.value = '创建资信库'	
}

const edit = function(res:any,i:Number){
	isEdit.value = true
	currentId.value = i
	currentData.value = res
	ruleForm.name = res.name
	ruleForm.description = res.description || ''
	title.value = '编辑资信库'
}
const closeDialog = () => {
	isEdit.value = false
}
const saving = ref(false)
const saveDialog = () => {
  ruleFormRef.value.validate((valid) => {
    if (valid) {
      // 验证通过
      if(currentId.value==0){
        // 创建资信库
        saving.value = true
        AddObj({name: ruleForm.name,description:ruleForm.description}).then((res) => {
          if (res.code == 2000) {
            getlist()
            isEdit.value = false
            ElMessage({
              type: 'success',
              message: '创建成功，正在自动获取企业工商信息...',
            })
            // 自动查询并填充工商信息
            const newLibraryId = res.data?.id
            if (newLibraryId) {
              AutoFillCompanyInfo(newLibraryId, ruleForm.name).then((fillRes) => {
                if (fillRes.code == 2000 && fillRes.data?.found) {
                  ElMessage({
                    type: 'success',
                    message: '企业工商信息已自动填入，请进入资信库核对',
                  })
                } else if (fillRes.code == 2000 && !fillRes.data?.found) {
                  ElMessage({
                    type: 'info',
                    message: fillRes.data?.msg || '未查询到工商信息，请手动填写',
                  })
                }
              }).catch(() => {
                // 静默失败，不影响主流程
              })
            }
          } else {
            ElMessage({
              type: 'error',
              message: '创建失败，请重试',
            })
          }
        }).catch((error) => {
          console.error('创建资信库失败:', error);
          ElMessage({
            type: 'error',
            message: '创建失败，请重试',
          });
        }).finally(() => {
          saving.value = false
        })
      }else {
        // 编辑资信库（名称 + 描述）
        Rename(currentId.value,{name: ruleForm.name, description: ruleForm.description}).then((res) => {
          if (res.code == 2000) {
            isEdit.value = false
            ElMessage({
              type: 'success',
              message: '修改成功',
            })
            // 更新本地列表数据
            const index = zskList.value.findIndex(item => item.id === currentId.value);
            if (index > -1) {
              zskList.value[index].name = ruleForm.name;
              zskList.value[index].description = ruleForm.description;
            }
          } else {
            ElMessage({
              type: 'error',
              message: '修改失败，请重试',
            })
          }
        }).catch((error) => {
          console.error('修改资信库名称失败:', error);
          ElMessage({
            type: 'error',
            message: '修改失败，请重试',
          });
        })
      }
    }
  })
}
const del = function(res:any, id:Number){
  ElMessageBox.confirm(
    '确定要删除这个资信库吗？',
    '删除确认',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'warning'
    }
  ).then(async () => {
    try {
      const res = await DelObj(id);
      if (res.code == 2000) {
        // 删除成功后从本地列表中移除
        const index = zskList.value.findIndex(item => item.id === id);
        if (index > -1) {
          zskList.value.splice(index, 1);
        }
        ElMessage({
          type: 'success',
          message: '删除成功'
        });
				getlist()
      }
    } catch (error) {
      console.error('删除资信库失败:', error);
      ElMessage({
        type: 'error',
        message: '删除失败，请重试'
      });
    }
  }).catch(() => {
    // 用户取消删除
  });
}

const goToList = function(res:any){
router.push({
    path: '/creditInformation/add',
    query: { id: res.id,name: res.name } // 传递真实的id
  })
}

// 分页处理函数
const handleSizeChange = (size: number) => {
  pageSize.value = size;
  currentPage.value = 1; // 切换每页条数时重置为第一页
  getlist();
};

const handleCurrentChange = (current: number) => {
  currentPage.value = current;
  getlist();
};
</script>

<style lang="scss" scoped>
.menu-el-row {
		.el-col {
			padding: 40px;
			box-sizing: border-box;
		}
	.title{
		color: #242d48;
		font-family: PingFangSC, PingFang SC;
		font-size: 24px;
		font-style: normal;
		font-weight: 500;
		line-height: 34px;
		padding-bottom:10px;
	}
	.zsk-content{
		margin-top: 20px;
		gap: 20px;
		flex-wrap: wrap; /* 允许卡片换行 */
		justify-content: flex-start; /* 确保卡片从左侧开始排列 */
		align-content: flex-start; /* 确保多行时从顶部开始排列 */
		height: 520px; /* 固定3行卡片的高度：3*160 + 2*20(间距) = 520px */
		overflow: auto; /* 超出部分滚动显示 */
		.zs-item:hover {
			transform: translateY(-2px);
			box-shadow: 0 8px 20px rgba(0,0,0,0.12);
		}
		.zs-item{
			width: calc(25% - 15px); /* 计算宽度确保一行显示4个卡片 */
			min-width: 280px; /* 设置最小宽度，防止屏幕太窄时变形 */
			height: 160px;
			padding: 20px;
			box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
			border-radius: 5px;
			background-color: #fff;
			color: #666;
			cursor: pointer;
			position: relative; /* 设置为相对定位，作为绝对定位元素的容器 */
			flex-shrink: 0; /* 防止卡片被压缩 */
		}
		.zs-title{
			color: #000;
			margin-bottom: 10px;
			font-weight: 400;
		}
	}
}
.flex{
	display: flex;
	align-items: center;
}

.pagination-container {
	margin-top: 20px;
	display: flex;
	justify-content: flex-end;
}
</style>
