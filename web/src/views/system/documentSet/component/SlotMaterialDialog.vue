<template>
  <el-dialog v-model="visible" title="选择材料" width="780px" top="8vh" :close-on-click-modal="false">
    <div class="sm-dialog">
      <div class="sm-tabs">
        <el-radio-group v-model="activeTab" size="small">
          <el-radio-button value="qualification">资质证书</el-radio-button>
          <el-radio-button value="performance">工程业绩</el-radio-button>
          <el-radio-button value="staff">人员</el-radio-button>
        </el-radio-group>
        <el-input v-model="keyword" placeholder="搜索名称/编号" clearable size="small" style="width: 200px" />
      </div>

      <div class="sm-list" v-loading="loading">
        <div
          v-for="item in filteredItems" :key="item.id"
          class="sm-item" :class="{ selected: isSelected(item) }"
          @click="toggleSelect(item)"
        >
          <el-checkbox :model-value="isSelected(item)" @click.stop @change="toggleSelect(item)" />
          <div class="sm-item-info">
            <div class="sm-item-name">{{ item.name }}</div>
            <div class="sm-item-meta">
              <span v-if="item.number">编号: {{ item.number }}</span>
              <span v-if="item.valid_to">有效期至: {{ item.valid_to }}</span>
              <span v-if="item.position">职位: {{ item.position }}</span>
            </div>
          </div>
        </div>
        <el-empty v-if="!loading && filteredItems.length === 0" description="暂无材料" :image-size="60" />
      </div>
    </div>

    <template #footer>
      <div class="sm-footer">
        <span class="sm-selected-count">已选 {{ selected.length }} 项</span>
        <div>
          <el-button @click="visible = false">取消</el-button>
          <el-button type="primary" @click="confirm" :disabled="selected.length === 0">确认</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

const props = defineProps<{
  modelValue: boolean
  libraryId: number | null
  nodeTitle?: string
}>()

const emit = defineEmits(['update:modelValue', 'confirm'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const activeTab = ref('qualification')
const keyword = ref('')
const loading = ref(false)
const items = ref<any[]>([])
const selected = ref<any[]>([])

const filteredItems = computed(() => {
  const k = keyword.value.trim().toLowerCase()
  if (!k) return items.value
  return items.value.filter((i) =>
    (i.name || '').toLowerCase().includes(k) || (i.number || '').toLowerCase().includes(k))
})

function isSelected(item: any) {
  return selected.value.some((s) => s.id === item.id && s._type === activeTab.value)
}

function toggleSelect(item: any) {
  const idx = selected.value.findIndex((s) => s.id === item.id && s._type === activeTab.value)
  if (idx >= 0) selected.value.splice(idx, 1)
  else selected.value.push({ ...item, _type: activeTab.value })
}

async function fetchItems() {
  if (!props.libraryId) { items.value = []; return }
  loading.value = true
  try {
    const map: Record<string, string> = {
      qualification: '/api/qualifications/',
      performance: '/api/performances/',
      staff: '/api/staff/',
    }
    const url = `${map[activeTab.value]}?library=${props.libraryId}&page_size=100`
    const res = await fetch(url, { headers: { 'Content-Type': 'application/json' } }).then((r) => r.json())
    items.value = (res.results || res.data || res || []).map((i: any) => ({ ...i, _type: activeTab.value }))
  } catch (e) {
    console.error('加载材料失败', e)
    items.value = []
  } finally {
    loading.value = false
  }
}

function confirm() {
  emit('confirm', { type: activeTab.value, items: selected.value.map((s) => ({ id: s.id, name: s.name, number: s.number, _type: s._type })) })
  visible.value = false
}

watch(() => props.modelValue, (v) => {
  if (v) { selected.value = []; fetchItems() }
})
watch(activeTab, () => { selected.value = []; fetchItems() })
</script>

<style scoped>
.sm-dialog { display: flex; flex-direction: column; gap: 12px; }
.sm-tabs { display: flex; justify-content: space-between; align-items: center; }
.sm-list { max-height: 50vh; overflow-y: auto; border: 1px solid #ebeef5; border-radius: 4px; }
.sm-item { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-bottom: 1px solid #f2f3f5; cursor: pointer; }
.sm-item:last-child { border-bottom: none; }
.sm-item:hover { background: #f5f7fa; }
.sm-item.selected { background: #ecf5ff; }
.sm-item-info { flex: 1; min-width: 0; }
.sm-item-name { font-size: 13px; color: #303133; }
.sm-item-meta { font-size: 11px; color: #909399; display: flex; gap: 12px; margin-top: 2px; }
.sm-footer { display: flex; justify-content: space-between; align-items: center; width: 100%; }
.sm-selected-count { font-size: 13px; color: #606266; }
</style>
