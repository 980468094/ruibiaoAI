<template>
  <div style="width: 100%;">

    <!-- 卡片滑动示例 -->
    <section class="mb-16">
      <div class="relative">
        <!-- 左滑动按钮 -->
        <!-- <button 
          @click="scrollCards(-1)"
          class="absolute left-0 top-1/2 -translate-y-1/2 z-10 bg-white/80 hover:bg-white text-primary w-10 h-10 rounded-full shadow-lg flex items-center justify-center transition-all duration-300 opacity-70 hover:opacity-100"
          style="width: 40px;height: 40px;"
          :disabled="currentCardIndex === 0"
          :class="{ 'opacity-50 cursor-not-allowed': currentCardIndex === 0 }"
        >
          <i class="fa fa-chevron-left text-xl"></i>
        </button> -->
        
        <!-- 可滑动内容区域 -->
        <div 
          ref="cardContainer"
          class="flex gap-6 overflow-x-auto scrollbar-hide pb-4 px-12 snap-x Cards"
          @scroll="handleCardScroll"
          @touchstart="handleTouchStart"
          @touchmove="handleTouchMove"
          @touchend="handleTouchEnd"
          @mousedown="handleMouseDown"
          @mousemove="handleMouseMove"
          @mouseup="handleMouseUp"
          @mouseleave="handleMouseUp"
        >
          <div 
            v-for="(card, index) in cards" 
            :key="index"
            :class=" `${card.ischeck ? ' weiting-ischeck cardItem' :'cardItem'} `" 
            @click="writingChoose(card, index)"
          >
            <div class="h-48" :class="card.bgClass">
              <img 
                :src="card.img" 
                class="cardImg"
              >
              <!-- <div v-if="card.tag" class="absolute top-4 right-4" :class="card.tagClass">
                {{ card.tag }}
              </div> -->
            </div>
            <div class="img-icon" @click.stop="imageView(card)" >预览</div>
           <div>{{ card.name }}</div>
          </div>
        </div>
        
        <!-- 右滑动按钮 -->
        <!-- <button 
          @click="scrollCards(1)"
          style="width: 40px;height: 40px;"
          class="absolute right-0 top-1/2 -translate-y-1/2 z-10 bg-white/80 hover:bg-white text-primary w-10 h-10 rounded-full shadow-lg flex items-center justify-center transition-all duration-300 opacity-70 hover:opacity-100"
          :disabled="currentCardIndex >= cards.length - 1"
          :class="{ 'opacity-50 cursor-not-allowed': currentCardIndex >= cards.length - 1 }"
        >
          <i class="fa fa-chevron-right text-xl"></i>
        </button> -->
    </div>
    </section>
  <avatarSelector1 v-model="selectImgVisible1" :imgUrl="imgUrl1" :title="title1" ref="avatarSelectorRef1" @viewImg="viewImg1"></avatarSelector1>

  </div>

</template>

<script setup lang="ts">
import { ref, onMounted, defineAsyncComponent } from 'vue';
import pic1 from '/@/assets/img/documentSet/table_style_-1.png'
import pic2 from '/@/assets/img/documentSet/table_style_0.png'
import subPic1 from '/@/assets/img/documentSet/table_style_pre_-1.png'
import subPic2 from '/@/assets/img/documentSet/table_style_pre_3.png'
const avatarSelector1 = defineAsyncComponent(() => import('/@/components/pictureView/index.vue'));
const emit = defineEmits<{
  (e: 'changePb', key: number): void;
}>();
interface  Writing {
  key: string,
  name: string,
  img: string,
  isCustomize: boolean,
  ischeck: boolean,
  subImg:string
}
const cards =ref<Writing[]> ([
  {
    key: 0,
    name:'常规文字',
    img: pic1,
    isCustomize: false,
    ischeck: true,
    subImg:subPic1
  },
  {
    key: 1,
    name:'图文并茂',
    img: pic2,
    isCustomize: false,
    ischeck: false,
     subImg:subPic2
  },
])


// 卡片容器引用
const cardContainer = ref<HTMLDivElement | null>(null);
const currentCardIndex = ref(0);
const cardWidth = ref(380); // 卡片宽度+间距


// 触摸/鼠标事件相关变量
const isDragging = ref(false);
const startX = ref(0);
const scrollLeft = ref(0);


// 初始化
onMounted(() => {
  // 计算卡片宽度（响应式）
  if (window.innerWidth < 768) {
    cardWidth.value = 300; // 移动端卡片宽度
  }
  
  // 窗口大小改变时重新计算
  window.addEventListener('resize', () => {
    cardWidth.value = window.innerWidth < 768 ? 300 : 380;
  });
});

// 卡片滚动控制
const scrollCards = (direction: number) => {
  if (!cardContainer.value) return;
  
  const newIndex = currentCardIndex.value + direction;
  if (newIndex >= 0 && newIndex < cards.value.length) {
    currentCardIndex.value = newIndex;
    cardContainer.value.scrollTo({
      left: newIndex * cardWidth.value,
      behavior: 'smooth'
    });
  }
};

// 监听卡片滚动事件，更新当前索引
const handleCardScroll = () => {
  if (!cardContainer.value) return;
  
  // 根据滚动位置计算当前卡片索引
  const index = Math.round(cardContainer.value.scrollLeft / cardWidth.value);
  if (index >= 0 && index < cards.value.length) {
    currentCardIndex.value = index;
  }
};

// 卡片触摸/鼠标拖拽事件处理
const handleTouchStart = (e: TouchEvent) => {
  if (!cardContainer.value) return;
  isDragging.value = true;
  startX.value = e.touches[0].pageX;
  scrollLeft.value = cardContainer.value.scrollLeft;
  cardContainer.value.classList.add('cursor-grabbing');
};

const handleMouseDown = (e: MouseEvent) => {
  if (!cardContainer.value) return;
  isDragging.value = true;
  startX.value = e.pageX;
  scrollLeft.value = cardContainer.value.scrollLeft;
  cardContainer.value.classList.add('cursor-grabbing');
};

const handleTouchMove = (e: TouchEvent) => {
  if (!isDragging.value || !cardContainer.value) return;
  e.preventDefault();
  const x = e.touches[0].pageX;
  const walk = (x - startX.value) * 1.5; // 灵敏度
  cardContainer.value.scrollLeft = scrollLeft.value - walk;
};

const handleMouseMove = (e: MouseEvent) => {
  if (!isDragging.value || !cardContainer.value) return;
  const x = e.pageX;
  const walk = (x - startX.value) * 1.5; // 灵敏度
  cardContainer.value.scrollLeft = scrollLeft.value - walk;
};

const handleTouchEnd = () => {
  if (!cardContainer.value) return;
  isDragging.value = false;
  cardContainer.value.classList.remove('cursor-grabbing');
  // 自动对齐到最近的卡片
  const index = Math.round(cardContainer.value.scrollLeft / cardWidth.value);
  currentCardIndex.value = Math.max(0, Math.min(index, cards.value.length - 1));
  cardContainer.value.scrollTo({
    left: currentCardIndex.value * cardWidth.value,
    behavior: 'smooth'
  });
};

const handleMouseUp = () => {
  if (!cardContainer.value) return;
  isDragging.value = false;
  cardContainer.value.classList.remove('cursor-grabbing');
  // 自动对齐到最近的卡片
  const index = Math.round(cardContainer.value.scrollLeft / cardWidth.value);
  currentCardIndex.value = Math.max(0, Math.min(index, cards.value.length - 1));
  cardContainer.value.scrollTo({
    left: currentCardIndex.value * cardWidth.value,
    behavior: 'smooth'
  });
};

let selectImgVisible1 = ref(false);
let imgUrl1 = ref('')
let title1 = ref('')
const imageView = function(res: Writing){
  selectImgVisible1.value = true
  imgUrl1.value = res.subImg
  title1.value = '预览'
}
const viewImg1 = function(){
  selectImgVisible1.value = false
}
const writingChoose = function(res: Writing,idx: number){
  emit('changePb',res.key)
  cards.value.forEach((item: Writing,index: number)=>{{
    if(index === idx){
      item.ischeck = true
    }else{
      item.ischeck = false
    }
  }
})
}
</script>

<style scoped>
/* 自定义工具类样式 */
.scrollbar-hide {
  -ms-overflow-style: none;
  scrollbar-width: none;
}

.scrollbar-hide::-webkit-scrollbar {
  display: none;
}

/* 平滑滚动 */
html {
  scroll-behavior: smooth;
}

/* 动画效果 */
.transition-all {
  transition-property: all;
  transition-timing-function: cubic-bezier(0.4, 0, 0.2, 1);
  transition-duration: 300ms;
}
.cardItem{
    align-items: center;
    border: 1px solid #e0e0e6;
    border-radius: 8px;
    box-sizing: border-box;
    cursor: pointer;
    display: flex;
    flex-direction: column;
    justify-content: center;
    padding: 8px;
    position: relative;
    flex-shrink: 0; 
    width: 270px;
    height: 206px;
}
.cardImg{
    height: 160px;
    position: relative;
    width: 252px;
}
.Cards{
    align-items: center;
    display: flex;
    flex-direction: row;
    flex-wrap: nowrap; 
    gap: 24px;
    height: 232px;
    overflow-x: auto;
    padding-right: 40px;
    scroll-behavior: smooth;
    width: 100%;
    -ms-overflow-style: none;
    scrollbar-width: none;
}
.img-icon{
    bottom: 35px;
    align-items: center;
    background-color: #fff;
    border: 1px solid #dfdfde;
    border-radius: 4px;
    display: flex;
    font-size: 12px;
    justify-content: center;
    position: absolute;
    left: 7px;
    padding: 2px 4px;
    z-index: 9;
}
.weiting-ischeck{
    background-color: #eef5ff;
    border: 2px solid #0052d9;
}
</style>
