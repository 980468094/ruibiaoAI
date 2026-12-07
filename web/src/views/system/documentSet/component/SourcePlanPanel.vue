<template>
  <div class="source-plan-panel" v-if="node">
    <div class="spp-header">
      <span class="spp-title">来源规划</span>
      <el-tag size="small" :type="sourceTagType">{{ sourceLabel }}</el-tag>
    </div>

    <div class="spp-section">
      <div class="spp-label">节点类型</div>
      <el-tag size="small" effect="plain">{{ nodeTypeLabel }}</el-tag>
    </div>

    <div class="spp-section">
      <div class="spp-label">槽位类型</div>
      <el-tag size="small" :type="slotTagType">{{ slotTypeLabel }}</el-tag>
    </div>

    <div class="spp-section" v-if="node.source_ref">
      <div class="spp-label">来源引用</div>
      <div class="spp-value">{{ node.source_ref }}</div>
    </div>

    <div class="spp-section" v-if="node.template_snapshot">
      <div class="spp-label">
        模板快照
        <el-button size="small" text @click="showSnapshot = !showSnapshot">
          {{ showSnapshot ? '收起' : '展开' }}
        </el-button>
      </div>
      <div v-if="showSnapshot" class="spp-snapshot">
        <div class="spp-snapshot-html" v-html="node.template_snapshot"></div>
      </div>
      <el-button size="small" text type="primary" @click="restoreSnapshot" v-if="node.template_snapshot !== node.content">
        还原快照
      </el-button>
    </div>

    <div class="spp-section" v-if="node.slot_type === 'material'">
      <div class="spp-label">材料槽位</div>
      <div class="spp-slot-status">
        <el-icon v-if="slotFilled" color="#67c23a"><CircleCheck /></el-icon>
        <el-icon v-else color="#e6a23c"><Warning /></el-icon>
        <span>{{ slotFilled ? `已选 ${confirmedCount} 项` : '待选择' }}</span>
      </div>
      <div class="spp-slot-items" v-if="confirmedItems.length">
        <el-tag v-for="c in confirmedItems" :key="c.id" size="small" effect="plain" class="spp-slot-tag">{{ c.name }}</el-tag>
      </div>
      <el-button size="small" text type="primary" @click="openMaterialDialog">选择材料</el-button>
    </div>

    <SlotMaterialDialog
      v-model="materialDialogVisible"
      :library-id="libraryId"
      :node-title="node.catalogue_title"
      @confirm="handleMaterialConfirm" />
  </div>
  <div class="source-plan-empty" v-else>请选择一个节点</div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import SlotMaterialDialog from './SlotMaterialDialog.vue'

const props = defineProps<{
  node: any
}>()

const emit = defineEmits(['restore-snapshot', 'update-slot-data'])

const showSnapshot = ref(false)
const materialDialogVisible = ref(false)

const libraryId = computed(() => props.node?.task?.company_id || props.node?.company_id || null)

const confirmedItems = computed(() => {
  try {
    const data = typeof props.node?.slot_data === 'string' ? JSON.parse(props.node.slot_data) : props.node?.slot_data
    return Array.isArray(data?.confirmed) ? data.confirmed : []
  } catch { return [] }
})
const confirmedCount = computed(() => confirmedItems.value.length)

function openMaterialDialog() { materialDialogVisible.value = true }

function handleMaterialConfirm(payload: { type: string; items: any[] }) {
  const current = { recommended: [], confirmed: [] }
  try {
    const raw = props.node?.slot_data
    const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
    if (parsed && typeof parsed === 'object') Object.assign(current, parsed)
  } catch { /* ignore */ }
  current.confirmed = payload.items
  emit('update-slot-data', current)
}

const NODE_TYPE_LABELS: Record<string, string> = {
  qualification: '资质', performance: '业绩', personnel: '人员',
  technical: '技术方案', business: '商务', management: '项目管理', other: '其他',
}
const SLOT_TYPE_LABELS: Record<string, string> = {
  simple: '简单槽位(自动填充)', material: '材料槽位(AI推荐)', text: '文本槽位(AI生成)',
}
const SOURCE_LABELS: Record<string, string> = {
  generated: 'AI生成', template: '模板插入', manual: '手动新增',
}

const nodeTypeLabel = computed(() => NODE_TYPE_LABELS[props.node?.node_type] || '未分类')
const slotTypeLabel = computed(() => SLOT_TYPE_LABELS[props.node?.slot_type] || '无')
const sourceLabel = computed(() => SOURCE_LABELS[props.node?.source] || props.node?.source || '-')

const sourceTagType = computed(() => {
  return { generated: 'info', template: 'success', manual: 'warning' }[props.node?.source] || 'info'
})
const slotTagType = computed(() => {
  return { simple: 'success', material: 'primary', text: 'info' }[props.node?.slot_type] || 'info'
})

const slotFilled = computed(() => {
  if (props.node?.slot_type !== 'material') return false
  try {
    const data = typeof props.node.slot_data === 'string' ? JSON.parse(props.node.slot_data) : props.node.slot_data
    return Array.isArray(data?.confirmed) && data.confirmed.length > 0
  } catch { return false }
})

function restoreSnapshot() {
  if (props.node?.template_snapshot) emit('restore-snapshot', props.node.template_snapshot)
}
</script>

<style scoped>
.source-plan-panel {
  width: 280px; min-width: 280px; border-left: 1px solid #ebeef5; background: #fafbfc;
  padding: 12px; overflow-y: auto; height: 100%; font-size: 13px;
}
.source-plan-empty {
  width: 280px; min-width: 280px; border-left: 1px solid #ebeef5; background: #fafbfc;
  display: flex; align-items: center; justify-content: center; color: #909399; font-size: 13px; height: 100%;
}
.spp-header { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid #ebeef5; }
.spp-title { font-weight: 600; font-size: 14px; }
.spp-section { margin-bottom: 12px; }
.spp-label { font-size: 12px; color: #909399; margin-bottom: 4px; display: flex; justify-content: space-between; align-items: center; }
.spp-value { color: #303133; word-break: break-all; }
.spp-snapshot { background: #fff; border: 1px solid #ebeef5; border-radius: 4px; padding: 8px; max-height: 200px; overflow: auto; margin: 4px 0; font-size: 12px; }
.spp-snapshot-html :deep(img) { max-width: 100%; }
.spp-slot-status { display: flex; align-items: center; gap: 4px; }
.spp-slot-items { display: flex; flex-wrap: wrap; gap: 4px; margin: 6px 0; }
.spp-slot-tag { max-width: 100%; }
</style>
