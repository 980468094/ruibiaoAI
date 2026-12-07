<template>
	<div class="add-container">
		<div class="steps" @click="onStepsClick">
			<el-steps :space="500" :active="currentStep" align-center finish-status="success">
				<el-step v-for="(title, i) in stepTitles" :key="i" :title="title"
					:class="{ 'step-clickable': i <= maxVisited }" />
			</el-steps>
		</div>
		<div class="step-container">
			<transition name="step-fade">
				<div>
					<!-- key 里必须带上标书 id：从标签栏在「A标书 / B标书」两个 /home 标签之间切换时，
					     路由只有 query 变化，本页组件不会重新挂载（父级 router-view 的 key 不含 fullPath），
					     若 key 只有 currentStep，step=2 与 step=3 都映射到同一下标 3，
					     子组件会被 keep-alive 命中缓存，继续显示上一份标书的内容。 -->
					<keep-alive>
						<component 
						lazy
						:is="currentComponent" 
						:key="`${route.query.id ?? 'new'}-${currentStep}`"
						:taskId="taskId"
						@nextStep="nextStep"
						v-model="currentStep"
						/>
					</keep-alive>
				</div>
			</transition>
		</div>
		<!-- <div class="steps-actions">
			<el-button 
				v-if="currentStep !== 0"
				@click="prevStep" 
			>
				上一步
			</el-button>
			<el-button 
				type="primary" 
				@click="nextStep"
				:disabled="currentStep === steps.length - 1"
			>
				下一步
			</el-button>
    	</div> -->
	</div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue';
import { ElSteps, ElStep, ElButton } from 'element-plus';
import { documentInfo } from '/@/stores/documentSetInfo'
const documentInfoStore = documentInfo()
// 步骤配置类型定义
interface StepConfig {
  title: string;
  description?: string;
  component: any; // 对应的组件
}


// 示例步骤组件
import Step1 from './component/stpeOne.vue';
import Step2 from './component/stpeTwo.vue';
import Step3 from './component/stpeThree.vue';
import Step4 from './component/stpeFour.vue';
import Step5 from './component/stpeExport.vue';
import { useRoute } from 'vue-router'

const route = useRoute()
// 步骤配置
const steps: StepConfig[] = [
  {
    title: '基本信息',
    description: '填写基本资料',
    component: Step1
  },
  {
    title: '内容设置',
    description: '配置主要内容',
    component: Step2
  },
  {
    title: '参数调整',
    description: '设置相关参数',
    component: Step3
  },
  {
    title: '完成',
    description: '确认并提交',
    component: Step4
  },
  {
    title: '完成',
    description: '确认并提交',
    component: Step5
  }
];
// 当前步骤索引
const currentStep = ref(null);
const taskId = ref(null);

// 步骤条标题（与 steps 数组顺序一致）
const stepTitles = ['标书设置', '招标文件解读', '目录编写', '正文编写', '格式设置'];
// 本次任务会话内已到达过的最大步骤：步骤条只允许跳回已到达的步骤，
// 未到达的步骤点击无响应，防止跳过前置步骤（如目录还没生成就进正文编写）。
// 跳回已到达步骤是安全的：keep-alive 缓存组件状态，第三步挂载时也会先
// 回显库里已生成数据而非重新生成。
const maxVisited = ref(0);

// 按路由 query 定位当前步骤，并清掉上一份标书遗留的目录数据。
// 抽成函数是因为它必须在两条路径上都执行（见下方 watch 说明）。
const syncStepFromRoute = () => {
  documentInfoStore.setTableData([]);
  taskId.value = null;
  if (route.query.step) {
    currentStep.value = Number(route.query.step) === 1 ? 1 : 3 as any
  } else {
    currentStep.value = 0 as any
  }
  // 切换任务/重新进入页面时重置可跳转范围：着陆步骤即为已到达的最大步骤
  maxVisited.value = Number(currentStep.value) || 0
};

onMounted(() => {
  syncStepFromRoute()
})

// 关键：点左侧「AI标书编写」菜单回到本页时，URL 变化只发生在 query 上
// （/home?id=x&step=3 → /home?refresh=xxx），命中的仍是同一个路由记录，
// router-view 未加 key（layout/routerView/parent.vue），组件会被复用而不是重新挂载，
// onMounted 不会再执行 —— 所以必须显式监听路由变化，否则步骤永远停在原处，回不到第一步。
watch(
  () => route.fullPath,
  () => {
    syncStepFromRoute()
  }
);

// 当前步骤对应的组件
const currentComponent = computed(() => {
  const index = Math.max(0, Math.min(currentStep.value ?? 0, steps.length - 1));
  return steps[index]?.component || steps[0].component;
});

// 上一步
// const prevStep = (id:number) => {
// 	console.log('上一步')
   
//     currentStep.value = id
  
// };
// 下一步
const nextStep = (step:number,id?:number) => {
    currentStep.value = step
    maxVisited.value = Math.max(maxVisited.value, step)
	taskId.value = id
};

// 点击步骤条跳转：仅允许回到本次会话内已到达过的步骤
const handleStepClick = (index: number) => {
  if (index > maxVisited.value) return;
  if (currentStep.value === index) return;
  currentStep.value = index;
};

// 事件委托：el-step 不透传 click，从容器按 DOM 序号反推点击了哪个步骤
const onStepsClick = (e: MouseEvent) => {
  const target = e.target as HTMLElement;
  const stepEl = target.closest('.el-step');
  if (!stepEl) return;
  const stepEls = Array.from(stepEl.parentElement?.querySelectorAll(':scope > .el-step') ?? []);
  const index = stepEls.indexOf(stepEl);
  if (index >= 0) handleStepClick(index);
};
</script>

<style scoped lang="scss">
.add-container{
 width: 100%;
 height: calc(100vh - 60px);
 padding: 10px;
 background-color: #fff;
}
.steps{
	width: 100%;
	height: 45px;
	background-color: #fff;
	margin:  0;
	padding-top:10px;
	border-radius: 5px;
}
.step-container{
	width: 100%;
	background-color: #fff;
	border-radius: 5px;
	// flex: 1;
	// display: flex;
	// overflow: hidden;
}
:deep(.el-step){
	position: relative;
}
:deep(.el-step.step-clickable){
	cursor: pointer;
}
:deep(.el-step__title){
	position: absolute;
	top:-6px;
	padding: 0 10px;
	left: calc(50% + 10px);
	background-color: #fff;
}
:deep(.el-step__head.is-success){
	color: #4285F4;
	border-color: #4285F4;
}
:deep(.el-step__title.is-success){
	color: #4285F4;
}
:deep(.el-step__icon-inner){
	font-size: 14px!important;
}
</style>
