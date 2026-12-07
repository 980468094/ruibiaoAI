<template>
	<fs-page>
		<el-row class="menu-el-row">
			<el-col :span="24">
				<div class="flex" style="justify-content: space-between;">
					<div>
						<div class="title">知识库</div>
						<div style="color: #333;">创建专属您的知识库，在标书中心引用知识库来编写标书 </div>
					</div >
					<div><el-button type="primary" @click="add" v-if="auth('per-knowledge:Create') || !isLogin">创建知识库</el-button></div>
            <!-- <div><el-button type="primary" @click="add">创建知识库</el-button></div> -->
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
						<div>{{ kk.file_size }}</div>
						<div style="position: absolute; bottom: 15px; right: 15px;">
							<el-button @click.stop="edit(kk,kk.id)" size="small" type="primary" v-if="auth('per-knowledge:Update')" >重命名</el-button>
							<el-button @click.stop="del(kk,kk.id)" size="small" v-if="auth('per-knowledge:Delete')" >删除</el-button>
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
			</el-col>
		</el-row>
		<el-dialog class="knowledge-dialog" :append-to-body="false" :title="title" v-model="isEdit" width="520px" @close="closeDialog">
		  	<div class="knowledge-dialog-body">
					<div class="knowledge-dialog-intro">
						<div class="knowledge-dialog-icon">个</div>
						<div>
							<div class="knowledge-dialog-heading">{{ currentId === 0 ? '创建个人知识库' : '重命名个人知识库' }}</div>
							<div class="knowledge-dialog-desc">用于保存个人常用素材、经验文档和参考资料，撰写标书时可快速调用。</div>
						</div>
					</div>
				<el-form
					ref="ruleFormRef"
					:model="ruleForm"
					:rules="rules"
					class="demo-ruleForm knowledge-form"
					status-icon
					label-position="top"
				>
					<el-form-item label="知识库名称" prop="name" >
						<el-input v-model="ruleForm.name" placeholder="请输入知识库名称" maxlength="50" show-word-limit clearable />
					</el-form-item>
				</el-form>
		  	</div>
		  	<template #footer>
				<span class="knowledge-dialog-footer">
					<el-button @click="closeDialog()">取消</el-button>
					<el-button type="primary" :loading="saving" @click="saveDialog()">
					确定
					</el-button>
				</span>
		  	</template>
		</el-dialog>
	</fs-page>
</template>

<script lang="ts" setup name="personKnowledge">
import { ref, reactive,inject, onMounted, computed, watch } from 'vue';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';
import { GetList, Rename, DelObj,AddObj } from './api';
import type { FormInstance, FormRules } from 'element-plus'
import { ElMessageBox,ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { useUserInfo } from '/@/stores/userInfo';
import { storeToRefs } from 'pinia';
import { auth } from '/@/utils/authFunction';
import { useLoginModal } from '/@/stores/loginModal';

const router = useRouter()
const loginModal = useLoginModal()
const zskList = ref([])
const userInfoStore = useUserInfo();
const { userInfos } = storeToRefs(userInfoStore);
// 匿名可见创建按钮（点击才提示登录）；登录后仍由按钮权限控制
const isLogin = computed(() => !!userInfos.value.username);
const kbtype = ref(userInfos.value.kb_type == 'enterprise')

// 分页相关变量
const currentPage = ref(1)
const pageSize = ref(12)
const totalCount = ref(0)

// 获取知识库列表
const getlist = async function(){
 try {
    
    const res = await GetList({kb_type: 'personal', limit: pageSize.value, page: currentPage.value});
    zskList.value = res.data || [];
    // 假设接口返回total字段表示总条数，如果不是，请根据实际接口返回调整
    totalCount.value = res.total || 0;
  } catch (error) {
    console.error('获取知识库列表失败:', error);
    // 如果获取失败，显示错误提示
    ElMessage({
      type: 'error',
      message: '获取知识库列表失败',
    })
  }
}
// 页面初始化时调用GetList方法获取知识库列表
onMounted( () => {
	// 匿名浏览不自动拉列表（避免 401 自动弹登录），点菜单可自由进入本页
	if (Session.get('token')) getlist()
});
// 弹窗登录后组件复用不重新挂载，监听登录态变化主动刷新列表
watch(() => userInfos.value.username, (val) => {
	if (val) getlist()
});
const isEdit = ref(false)
const currentId = ref(0)
const currentData = ref({})

interface RuleForm {
  name: string
}

const ruleFormRef = ref<FormInstance>()
let ruleForm = reactive<RuleForm>({
    name: ''
})
const rules = reactive<FormRules<RuleForm>>({
  name: [
    { required: true, message: '名称不能为空', trigger: 'blur' },
  ]
})
const title = ref('创建知识库')
const add = function(){
	// 点「创建知识库」内容才提示登录（匿名弹窗，已登录放行）
	if (!loginModal.requireLogin()) return;
	isEdit.value = true
	currentId.value = 0
	currentData.value = {}
	ruleForm.name = ''
	title.value = '创建知识库'	
}

const edit = function(res:any,i:Number){
	isEdit.value = true
	currentId.value = i
	currentData.value = res
	ruleForm.name = res.name
	title.value = '重命名知识库'
}
const closeDialog = () => {
	isEdit.value = false
}
// 提交中标志：请求返回前弹窗不关闭，连点「确定」会重复创建同名知识库，需加锁
const saving = ref(false)
const saveDialog = () => {
  if (saving.value) return
  ruleFormRef.value.validate((valid) => {
    if (valid) {
      // 验证通过
      saving.value = true
      if(currentId.value==0){
        // 创建知识库
        AddObj({name: ruleForm.name, "kb_type": 'personal'}).then((res) => {
          if (res.code == 2000) {
            getlist()
            isEdit.value = false
            ElMessage({
              type: 'success',
              message: '创建成功',
            })
          } else {
            ElMessage({
              type: 'error',
              message: '创建失败，请重试',
            })
          }
        }).catch((error) => {
          console.error('创建知识库失败:', error);
          ElMessage({
            type: 'error',
            message: '创建失败，请重试',
          });
        }).finally(() => {
          saving.value = false
        })
      }else {
        // 重命名知识库
        Rename(currentId.value,{name: ruleForm.name}).then((res) => {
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
            }
          } else {
            ElMessage({
              type: 'error',
              message: '修改失败，请重试',
            })
          }
        }).catch((error) => {
          console.error('修改知识库名称失败:', error);
          ElMessage({
            type: 'error',
            message: '修改失败，请重试',
          });
        }).finally(() => {
          saving.value = false
        })
      }
    }
  })
}
const del = function(res:any, id:Number){
  ElMessageBox.confirm(
    '确定要删除这个知识库吗？',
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
        ElMessage({
          type: 'success',
          message: '删除成功'
        });
        getlist()
      }
    } catch (error) {
      console.error('删除知识库失败:', error);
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
    path: '/personKnowledge/list',
    query: { id: res.id,name:res.name } // 传递真实的id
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
		padding: 0 10px;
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

.z-index-max {
	z-index: 9999;
}
</style>
