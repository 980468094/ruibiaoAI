<template>
  <div
    v-show="showButton"
    id="back-to-top-btn"
    class="back-to-top-btn"
    @click="scrollToTop"
    title="回到顶部"
  >
    <el-icon><ArrowUp /></el-icon>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, watch } from 'vue';
import { ArrowUp } from '@element-plus/icons-vue';

// 组件属性定义
interface Props {
  // 滚动容器的选择器，默认为window
  scrollContainer?: string;
  // 显示按钮的滚动阈值，默认为100px
  threshold?: number;
  // 是否启用平滑滚动，默认为true
  smooth?: boolean;
  // 按钮尺寸，默认为45px
  size?: number;
  // 按钮颜色，默认为蓝色
  color?: string;
  // 图标颜色，默认为白色
  iconColor?: string;
}

// 接收组件属性
const props = withDefaults(defineProps<Props>(), {
  scrollContainer: '',
  threshold: 100,
  smooth: true,
  size: 45,
  color: '#2563eb',
  iconColor: 'white'
});

// 控制按钮显示状态
const showButton = ref(false);

// 获取滚动容器元素
const getScrollContainer = (): HTMLElement | Window => {
  if (props.scrollContainer) {
    const container = document.querySelector(props.scrollContainer) as HTMLElement;
    if (container) {
      return container;
    }
  }
  return window;
};

// 获取当前滚动位置
const getScrollPosition = (): number => {
  const container = getScrollContainer();
  if (container instanceof Window) {
    return window.pageYOffset || document.documentElement.scrollTop || document.body.scrollTop || 0;
  } else {
    return container.scrollTop;
  }
};

// 监听滚动事件
const handleScroll = () => {
  showButton.value = getScrollPosition() > props.threshold;
};

// 滚动到顶部
const scrollToTop = () => {
  const container = getScrollContainer();
  const options: ScrollToOptions = { top: 0 };
  
  if (props.smooth) {
    options.behavior = 'smooth';
  }
  
  if (container instanceof Window) {
    window.scrollTo(options);
  } else {
    container.scrollTo(options);
  }
};

// 组件挂载时添加事件监听
onMounted(() => {
  const container = getScrollContainer();
  if (container instanceof Window) {
    window.addEventListener('scroll', handleScroll);
  } else {
    container.addEventListener('scroll', handleScroll);
  }
  // 初始化时检查一次滚动位置
  handleScroll();
});

// 组件卸载时移除事件监听
onUnmounted(() => {
  const container = getScrollContainer();
  if (container instanceof Window) {
    window.removeEventListener('scroll', handleScroll);
  } else {
    container.removeEventListener('scroll', handleScroll);
  }
});

// 监听属性变化，更新按钮样式
watch(() => props, () => {
  const button = document.getElementById('back-to-top-btn');
  if (button) {
    button.style.width = `${props.size}px`;
    button.style.height = `${props.size}px`;
    button.style.backgroundColor = props.color;
    button.style.color = props.iconColor;
  }
}, { deep: true });
</script>

<style scoped lang="scss">
/* 回到顶部按钮样式 - 增强选择器优先级但不影响显示/隐藏状态 */
#back-to-top-btn {
  position: fixed !important;
  bottom: 30px !important;
  right: 30px !important;
  width: 45px !important;
  height: 45px !important;
  background-color: #2563eb !important;
  color: white !important;
  border-radius: 50% !important;
  display: flex;
  align-items: center !important;
  justify-content: center !important;
  cursor: pointer !important;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.15) !important;
  z-index: 9999 !important;
  border: 2px solid white !important;
  animation: fadeIn 0.5s ease-out !important;
}

/* 淡入动画 */
@keyframes fadeIn {
  from {
    opacity: 0;
    transform: translateY(20px) scale(0.8);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

/* 悬停效果 */
#back-to-top-btn:hover {
  background-color: #1d4ed8 !important;
  transform: translateY(-3px) !important;
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.2) !important;
}

/* 图标样式 */
#back-to-top-btn :deep(el-icon) {
  font-size: 20px !important;
  animation: pulseIcon 2s infinite ease-in-out !important;
}

/* 图标脉冲动画 */
@keyframes pulseIcon {
  0%, 100% {
    transform: scale(1);
  }
  50% {
    transform: scale(1.2);
  }
}

/* 点击按钮动画 */
#back-to-top-btn:active {
  animation: clickEffect 0.3s ease-in-out !important;
}

@keyframes clickEffect {
  0% {
    transform: scale(1);
  }
  50% {
    transform: scale(0.9);
  }
  100% {
    transform: scale(1);
  }
}

/* 确保按钮在显示时的样式 */
#back-to-top-btn {
  /* 移除强制显示的样式，让v-show正常工作 */
  display: flex;
  visibility: visible;
  opacity: 1;
}
</style>