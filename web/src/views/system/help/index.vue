<template>
  <div class="help-page">
    <!-- 左侧目录 -->
    <aside class="help-side">
      <div class="help-side-head">
        <div class="help-side-title">
          <el-icon><ele-QuestionFilled /></el-icon>
          <span>使用手册</span>
        </div>
        <el-input v-model="keyword" size="small" placeholder="搜索章节" clearable>
          <template #prefix>
            <el-icon><ele-Search /></el-icon>
          </template>
        </el-input>
      </div>
      <el-scrollbar class="help-toc">
        <div
          v-for="item in filteredToc"
          :key="item.id"
          class="toc-item"
          :class="[`lv${item.level}`, { active: activeId === item.id }]"
          @click="scrollTo(item.id)"
        >
          {{ item.text }}
        </div>
        <el-empty v-if="filteredToc.length === 0" description="没有匹配的章节" :image-size="60" />
      </el-scrollbar>
      <div class="help-side-foot">
        <el-button text size="small" @click="downloadMd">
          <el-icon><ele-Download /></el-icon>
          下载离线版
        </el-button>
      </div>
    </aside>

    <!-- 右侧正文 -->
    <main class="help-main">
      <div class="help-toolbar">
        <el-button text @click="goBack">
          <el-icon><ele-ArrowLeft /></el-icon>
          返回
        </el-button>
        <div class="help-toolbar-title">帮助中心 / 使用手册</div>
        <el-button class="help-drawer-btn" text @click="drawerVisible = true">
          <el-icon><ele-Menu /></el-icon>
          目录
        </el-button>
      </div>
      <el-scrollbar ref="bodyRef" class="help-body" @scroll="onScroll">
        <article ref="articleRef" class="manual-body" v-html="html"></article>
        <div class="manual-end">—— 本手册随产品迭代更新，以实际界面为准 ——</div>
      </el-scrollbar>
    </main>

    <!-- 窄屏目录抽屉 -->
    <el-drawer v-model="drawerVisible" direction="ltr" size="78%" title="使用手册目录">
      <el-input v-model="keyword" size="small" placeholder="搜索章节" clearable style="margin-bottom: 10px">
        <template #prefix>
          <el-icon><ele-Search /></el-icon>
        </template>
      </el-input>
      <div
        v-for="item in filteredToc"
        :key="item.id"
        class="toc-item toc-item--drawer"
        :class="[`lv${item.level}`, { active: activeId === item.id }]"
        @click="scrollTo(item.id, true)"
      >
        {{ item.text }}
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts" name="helpManual">
import { computed, nextTick, onMounted, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import MarkdownIt from 'markdown-it';
import manualRaw from './manual.md?raw';

interface TocItem {
  id: string;
  text: string;
  level: number;
}

const route = useRoute();
const router = useRouter();

const articleRef = ref<HTMLElement>();
const bodyRef = ref<any>();
const keyword = ref('');
const activeId = ref('');
const drawerVisible = ref(false);
const toc = ref<TocItem[]>([]);

// html: false —— 手册内容为纯 Markdown，禁止原始 HTML，避免 XSS
const md = new MarkdownIt({
  html: false,
  breaks: true,
  linkify: true,
  typographer: false,
});

// markdown-it 不渲染任务清单，先替换成字符，避免出现 "- [ ]" 原文
const prepared = manualRaw
  .replace(/^(\s*)- \[ \] /gm, '$1- ☐ ')
  .replace(/^(\s*)- \[[xX]\] /gm, '$1- ☑ ');

const html = ref(md.render(prepared));

// 渲染后给标题补 id，生成左侧目录
const buildToc = () => {
  const root = articleRef.value;
  if (!root) return;
  const headings = Array.from(root.querySelectorAll('h2, h3')) as HTMLElement[];
  toc.value = headings.map((el, i) => {
    const id = `sec-${i}`;
    el.id = id;
    return {
      id,
      text: el.textContent?.trim() || '',
      level: Number(el.tagName.slice(1)),
    };
  });
  if (!activeId.value && toc.value.length) activeId.value = toc.value[0].id;
};

const filteredToc = computed(() => {
  const k = keyword.value.trim();
  if (!k) return toc.value;
  return toc.value.filter((item) => item.text.includes(k));
});

const scrollTo = (id: string, fromDrawer = false) => {
  const wrap = bodyRef.value?.wrapRef as HTMLElement | undefined;
  const el = articleRef.value?.querySelector<HTMLElement>(`#${id}`);
  if (wrap && el && bodyRef.value?.setScrollTop) {
    const top = el.getBoundingClientRect().top - wrap.getBoundingClientRect().top + wrap.scrollTop;
    bodyRef.value.setScrollTop(Math.max(top - 16, 0));
  }
  activeId.value = id;
  if (fromDrawer) drawerVisible.value = false;
};

// 滚动时高亮当前章节（以滚动容器为基准，避免 offsetParent 差异）
const onScroll = () => {
  const root = articleRef.value;
  const wrap = bodyRef.value?.wrapRef as HTMLElement | undefined;
  if (!root || !wrap || !toc.value.length) return;
  const wrapTop = wrap.getBoundingClientRect().top;
  let current = toc.value[0].id;
  for (const item of toc.value) {
    const el = root.querySelector<HTMLElement>(`#${item.id}`);
    if (el && el.getBoundingClientRect().top - wrapTop <= 80) current = item.id;
  }
  activeId.value = current;
};

const goBack = () => {
  // 新标签页打开时没有上一页，回落到标书列表
  if (window.history.state?.back) router.back();
  else router.push('/documentSet');
};

const downloadMd = () => {
  const blob = new Blob([manualRaw], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = '睿标AI产品使用手册.md';
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
};

onMounted(async () => {
  await nextTick();
  buildToc();
  // 支持 /help?chapter=目录编写 按章节名直达，/help#sec-12 按锚点直达
  const chapter = route.query.chapter;
  if (typeof chapter === 'string' && chapter.trim()) {
    const matched = toc.value.find((item) => item.text.includes(chapter.trim()));
    if (matched) scrollTo(matched.id);
    return;
  }
  const hash = route.hash?.replace('#', '');
  if (hash && toc.value.some((item) => item.id === hash)) scrollTo(hash);
});
</script>

<style scoped lang="scss">
.help-page {
  display: flex;
  height: calc(100vh - 60px);
  padding: 10px;
  box-sizing: border-box;
  background: #f3f5f8;
}

/* ============ 左侧目录 ============ */
.help-side {
  width: 268px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
  overflow: hidden;
}

.help-side-head {
  padding: 14px 14px 10px;
  border-bottom: 1px solid #f0f2f5;
}

.help-side-title {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
  font-size: 15px;
  font-weight: 600;
  color: #303133;
  .el-icon {
    color: #409eff;
  }
}

.help-toc {
  flex: 1;
  padding: 8px 8px 12px;
}

.toc-item {
  padding: 7px 10px;
  margin-bottom: 2px;
  font-size: 13px;
  line-height: 1.5;
  color: #4e5969;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
  &:hover {
    background: #f2f7ff;
    color: #1a6fe8;
  }
  &.lv3 {
    padding-left: 24px;
    font-size: 12.5px;
    color: #6b7480;
  }
  &.active {
    background: #e8f2ff;
    color: #1a6fe8;
    font-weight: 600;
  }
}

.toc-item--drawer {
  margin-bottom: 4px;
}

.help-side-foot {
  padding: 8px 12px;
  border-top: 1px solid #f0f2f5;
  text-align: right;
}

/* ============ 右侧正文 ============ */
.help-main {
  flex: 1;
  min-width: 0;
  margin-left: 10px;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
  overflow: hidden;
}

.help-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 44px;
  padding: 0 14px;
  border-bottom: 1px solid #f0f2f5;
  flex-shrink: 0;
}

.help-toolbar-title {
  font-size: 13px;
  color: #909399;
}

.help-drawer-btn {
  margin-left: auto;
  display: none;
}

.help-body {
  flex: 1;
  :deep(.el-scrollbar__view) {
    padding: 28px 20px 40px;
  }
}

.manual-end {
  max-width: 900px;
  margin: 28px auto 0;
  text-align: center;
  font-size: 12px;
  color: #b0b5bd;
}

/* ============ Markdown 样式 ============ */
.manual-body {
  max-width: 900px;
  margin: 0 auto;
  font-size: 14.5px;
  line-height: 1.9;
  color: #303133;
  word-break: break-word;

  :deep(h1) {
    margin: 0 0 18px;
    font-size: 26px;
    font-weight: 700;
    color: #1f2329;
  }

  :deep(h2) {
    margin: 40px 0 16px;
    padding: 0 0 10px 12px;
    font-size: 21px;
    font-weight: 600;
    color: #1f2329;
    line-height: 1.4;
    border-left: 4px solid #409eff;
    border-bottom: 1px solid #eef0f3;
  }

  :deep(h3) {
    margin: 28px 0 12px;
    font-size: 17px;
    font-weight: 600;
    color: #1f2329;
  }

  :deep(h4) {
    margin: 20px 0 10px;
    font-size: 15px;
    font-weight: 600;
    color: #1f2329;
  }

  :deep(p) {
    margin: 10px 0;
  }

  :deep(a) {
    color: #1a6fe8;
    text-decoration: none;
    &:hover {
      text-decoration: underline;
    }
  }

  :deep(ul),
  :deep(ol) {
    margin: 8px 0;
    padding-left: 24px;
  }

  :deep(li) {
    margin: 4px 0;
  }

  :deep(blockquote) {
    margin: 14px 0;
    padding: 10px 14px;
    background: #f5f9ff;
    border-left: 3px solid #a3c7ff;
    border-radius: 0 6px 6px 0;
    color: #5a6572;
    p {
      margin: 4px 0;
    }
  }

  :deep(table) {
    width: 100%;
    margin: 16px 0;
    border-collapse: collapse;
    font-size: 13.5px;
    line-height: 1.7;
    display: table;
  }

  :deep(th),
  :deep(td) {
    padding: 9px 12px;
    border: 1px solid #e6e9ee;
    text-align: left;
    vertical-align: top;
  }

  :deep(th) {
    background: #f6f8fb;
    font-weight: 600;
    color: #3d4650;
    white-space: nowrap;
  }

  :deep(tr:nth-child(even) td) {
    background: #fcfdff;
  }

  :deep(code) {
    padding: 2px 6px;
    background: #f4f5f7;
    border-radius: 4px;
    font-family: Consolas, Monaco, 'Courier New', monospace;
    font-size: 13px;
    color: #c7254e;
  }

  :deep(pre) {
    margin: 14px 0;
    padding: 14px 16px;
    background: #f7f8fa;
    border: 1px solid #eef0f3;
    border-radius: 6px;
    overflow-x: auto;
    code {
      padding: 0;
      background: transparent;
      color: #3d4650;
      font-size: 13px;
      line-height: 1.7;
    }
  }

  :deep(hr) {
    margin: 28px 0;
    border: none;
    border-top: 1px dashed #e2e6ec;
  }

  :deep(strong) {
    color: #1f2329;
  }
}

/* 窄屏：隐藏左侧目录，改用抽屉 */
@media (max-width: 960px) {
  .help-side {
    display: none;
  }
  .help-main {
    margin-left: 0;
  }
  .help-drawer-btn {
    display: inline-flex;
  }
  .help-body :deep(.el-scrollbar__view) {
    padding: 18px 14px 32px;
  }
  .manual-body :deep(h2) {
    font-size: 18px;
  }
  .manual-body :deep(table) {
    font-size: 12.5px;
  }
}
</style>
