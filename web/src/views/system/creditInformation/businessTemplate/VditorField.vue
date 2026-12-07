<template>
  <div ref="containerRef" />
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue';
import Vditor from 'vditor';
import 'vditor/dist/index.css';

/**
 * fast-crud 自定义组件：markdown 编辑器（vditor）
 * 用于商务模板 content 字段的直接编辑，v-model 为 markdown 文本
 */
const props = defineProps<{ modelValue?: string; disabled?: boolean }>();
const emit = defineEmits(['update:modelValue']);

const containerRef = ref<HTMLDivElement | null>(null);
let vditor: Vditor | null = null;

onMounted(async () => {
  await nextTick();
  if (!containerRef.value) return;
  vditor = new Vditor(containerRef.value, {
    height: 480,
    value: props.modelValue || '',
    cache: { enable: false },
    input: (v: string) => emit('update:modelValue', v),
  });
});

watch(
  () => props.modelValue,
  (v) => {
    if (vditor && v !== undefined && v !== vditor.getValue()) {
      vditor.setValue(v || '');
    }
  }
);

onBeforeUnmount(() => {
  if (vditor) vditor.destroy();
});
</script>
