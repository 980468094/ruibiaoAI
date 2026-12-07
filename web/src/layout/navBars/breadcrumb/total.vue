<template>
  <div class="box" >
  <!-- 会员中心入口：超管免计费，不需要看到额度入口 -->
  <span v-if="!isSuperuser" class="billing-entry" @click="goBilling">
    <el-icon class="billing-entry-icon"><ele-GoldMedal /></el-icon>
    会员中心
  </span>
  <!-- <p style="color: #FE8D00;">总字额：{{total}}</p>&nbsp; -->
  <!-- 修改这一行，绑定点击事件和动态 class -->
  <!-- <img
    src="../../../assets/img/刷新.png"
    alt="刷新"
    @click="handleRefreshClick"
    width="12"
    style="cursor: pointer;"
    :class="{ 'rotating': isRotating }"
    class="refresh-icon"
  /> -->

  <!-- <el-button
    style="height: 20px; margin-right: 5px; background-color: #FE8D00 !important; color: #fff"
    @click="centerDialogVisible = true"
  >
    充值
  </el-button> -->
</div>
</template>

<script lang='ts' setup>
import { ref, computed, onMounted } from 'vue';
import { useRouter } from 'vue-router';
import { storeToRefs } from 'pinia';
import { useUserInfo } from '/@/stores/userInfo';

const router = useRouter();
const { userInfos } = storeToRefs(useUserInfo());
const isSuperuser = computed(() => !!userInfos.value.is_superuser);
const goBilling = () => router.push('/billing');

const total = ref('');
const isRotating = ref(false); // 控制是否正在旋转
// 点击刷新图标：触发旋转动画 + 请求数据
const handleRefreshClick = async () => {
  isRotating.value = true; // 开始旋转动画

  try {
    // const res = await service.get('/word/balance/');
    // total.value = res.data.balance;
    // console.log(res);
  } catch (error) {
    console.error('获取总数失败：', error);
    total.value = '获取总数失败：';
  }

  // 1秒后停止旋转（与动画时间一致）
  setTimeout(() => {
    isRotating.value = false;
  }, 400);
};

// 你可以保留这个，但推荐统一用上面的 handleRefreshClick
const getTotal = async () => {
  await handleRefreshClick();
};

onMounted(() => {
  getTotal(); // 页面加载时获取一次
});
</script>

<style scoped>
/* 定义旋转动画：360度，1秒，匀速 */
@keyframes rotate360 {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

/* 当图标有 rotating 类时，执行旋转 */
.refresh-icon.rotating {
  animation: rotate360 0.4s linear;
}

/* 以下是你原有的样式，保持不变 */
:deep(.el-overlay .el-overlay-dialog .el-dialog .el-dialog__body){
  padding: 0!important;
}
:deep(.el-dialog){
  padding: 0!important;
}
:deep(.el-dialog__header){
  padding: 0!important;
}
span:hover{
  color:#FE8D00 ;
}

.box {
  display: flex;
  align-items: center;
  gap: 4px;
}

.billing-entry {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
  padding: 0 10px;
  white-space: nowrap;
  color: var(--next-bg-topBarColor);
}

.billing-entry-icon {
  font-size: 15px;
  color: #fe8d00;
}

.billing-entry:hover {
  color: #FE8D00;
}
</style>
