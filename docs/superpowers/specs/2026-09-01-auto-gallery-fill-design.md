# 标书正文自动配图（V1 占位符→语义填充 + 配图审核面板）设计

日期：2026-09-01
状态：已确认（方案 V1）

## 背景与问题

现状（方案 B，已实现）：LLM 生成正文时在需配图处写 `[图：xxx]` 占位符，用户在正文编辑页点「插入图库图片」按钮，检索任务关联图库后逐处手动插入。用户痛点：正文占位符可能几十处，每处都要从图库很多张图里人工检索、翻看、点选，工作量大。

优化目标：图片自动出现在正文对应位置，用户只需整体审核、替换不合适的。

## 决策回顾

| 项 | 决策 |
|---|---|
| 自动化程度 | 全自动插入 + 整体审核 |
| 低置信度处理 | 全量强制插入 top1（无阈值拦截） |
| 审核交互 | 配图审核面板（缩略图 + 占位符原描述 + 匹配度 + 替换/删除） |
| 实现机制 | V1：LLM 只写占位符，后端语义填充（不用生成中 agent 插 URL） |

### 为什么选 V1
生成中让 agent 直接输出真实图片 URL（方案 V2）正是当初退回方案 B 的原因：Copilot agent 输出严格逐行格式不可靠、会编造链接。V1 把不可靠的"LLM 生成 URL"换成可测的确定性语义匹配：LLM 仍只写描述性占位符（其擅长的事），后端用占位符描述做 Milvus 向量检索确定性替换。

## 关键现状（复用已有能力）

- 图库图片上传后经 Qwen3VL 识别生成 `description`，并用 bge-large-zh-v1.5 向量化写入 Milvus `picture_manage` 集合（1024 维，COSINE，含 `image_id/gallery_id/creator` 过滤维度）。**语义检索基础设施已存在**。
- 现有 `gallery_search.py`（`GET /api/gallery/search/`）只做 `title/description` 的 `icontains` 模糊匹配，未用向量。
- 正文内容按节点存 `TaskCatalogueFull.content`；生成 SSE 流在 `write_full_content.py:event_stream_concurrent`，节点完成在 `done` 事件分支（主线程处理，天然串行）。
- 代理 URL 端点 `/api/system/file/{file_list_id}/proxy/` 长期有效，正文显示与导出都用它（`build_public_url` 生成）。

## 第 1 节：触发时机与数据流

图片填充挂在每节点生成完成的 `done` 事件上（`write_full_content.py:584`，主线程处理）：

```
copilot writer 产出章节文本（含 [图：xxx] 占位符）
        │
        ▼  主线程 done 分支
full_text = process_mermaid_charts(...)              # 现有：先处理 mermaid
        │
        ▼  新增：自动配图
full_text, meta, used = fill_placeholders(full_text, task_id, used_pic_ids)
   · 正则找 [图：xxx]
   · 批量 embed 占位符描述（一次 API 调用）
   · Milvus 检索 top1（filter gallery_id in 任务图库 + 排除已用）
   · [图：xxx] → ![描述](代理URL)
   · 记录 {placeholder, image_id, url, score, alt}
        │
        ▼
catalog_instance.content = full_text                 # 落库（DB 即成图，导出安全）
catalog_instance.picture_auto_meta = meta            # 新增 JSONField
        │
        ▼  SSE question_complete 事件（chunk 字段携带最终含图内容）
前端覆盖该节点 clientSides.html → 编辑器与 DB 一致
```

三个关键点：
1. **DB 即成图** → 导出（export_bid）读 DB，不会漏占位符。
2. **前端流式期间仍显示占位符**，节点完成时被替换成图（渐进式，无中途跳动）。
3. **跨章去重**：`used_pic_ids` 与现有 `used_cert_urls` 并列，主线程串行更新，同一张图全书只插一次。

## 第 2 节：后端组件

### ① 新增 `media_gallery/auto_fill.py`（核心纯函数，可单测）

- `parse_placeholders(content) -> list[str]`：正则 `\[图[：:]\s*(.*?)\]` 提取占位符描述，与现有前端预填检索词的正则格式一致。
- `fill_placeholders(content, task_id, used_pic_ids) -> (content, meta_list, used_pic_ids)`（调用方在 `write_full_content` 只有 `task_id`，`gallery_ids` 由内部从 `task.picture_id` 解析）：
  1. 无占位符 → 直接返回原文。
  2. 取任务图库 `picture_id` 中 `parse_status='解析成功'` 且已有 Milvus `ids` 的图。
  3. `embed_query` 批量向量化占位符描述（复用 `media_gallery/embeddings.py`）。
  4. Milvus 检索 `picture_manage`，filter `gallery_id in [...] and image_id not in used`，每占位符取 top1。
  5. 替换 `[图：xxx]` → `![描述](proxy_url)`，alt 用占位符描述，proxy URL 用 `build_public_url` 生成。
  6. 无候选图（库空 / 未解析）→ 保留占位符，meta 记 `unmatched: true`。
  7. 保持占位符在 meta 中的原始顺序。

### ② `media_gallery/utils.py` 加检索函数

- `search_pictures(query_vectors, gallery_ids, exclude_image_ids, topk=1) -> list[(image_id, score)]`：集合已有 `gallery_id/image_id/creator` 维度字段与 COSINE AUTOINDEX，直接复用 MilvusClient.search。

### ③ 数据模型

- `TaskCatalogueFull` 加 `picture_auto_meta = models.JSONField(default=list)`，存：
  ```json
  [
    {"placeholder": "图：污水处理厂现场照片", "image_id": 123, "url": "http://host/api/system/file/456/proxy/", "score": 0.87, "alt": "污水处理厂现场照片"},
    {"placeholder": "图：设备照片", "unmatched": true}
  ]
  ```

### ④ 接入点

- `write_full_content.py` 的 `done` 分支：`process_mermaid_charts` 之后、落库之前调用填充；`question_complete` 的 `chunk` 字段从 `''` 改为携带最终 `full_text`。

### ⑤ 元数据同步接口

- `POST /api/gallery/auto-fill-meta/ {node_id, meta}`：前端面板「替换/删除」后回写 meta，避免 DB 与面板漂移。
- 权限：`IsAuthenticated`（与 `GallerySearchView` 一致），视图内校验节点归属。

## 第 3 节：前端组件

### ① `stpeFour.vue`（生成流）

- `question_complete` 处理：`chunk` 非空时**覆盖**该节点 `clientSides.html`（现在只有 html 为空时才填充，需改为始终用最终版覆盖），保证流式占位符最终被含图内容替换。

### ② `stpeFourMenu.vue`（节点编辑器）

- 工具栏加「配图审核」按钮 → `el-drawer` 抽屉面板。
- 面板数据源：节点内容接口（`getCatalogue` 加载链路）返回里带上 `picture_auto_meta`。
- 面板按 meta 分两区：
  - **已自动配图**：每项 = 缩略图(代理URL) + 占位符原描述 + 匹配度得分 + 操作
    - `[替换]` → 复用现有图库检索弹窗，选中后**按 meta 里的 url 精确匹配正文中对应的 `![](url)` 做替换**（不用光标定位），并更新 meta 回写。
    - `[删除]` → 移除该图（正文对应 `![]()` 行删除），更新 meta 回写。
  - **未匹配占位符**：原文展示 `[图：xxx]`，`[手动插入]` 打开现有检索弹窗插到该处。
- 现有「插入图库图片」按钮保留不动（手动补插/替换兜底）。

### ③ `api.ts`

- 加 `getTaskAutoFillMeta(node_id)`、`updateTaskAutoFillMeta(node_id, meta)` 两个调用。

## 第 4 节：错误处理

核心原则：**配图失败绝不能拖垮生成流**。

- `fill_placeholders` 整体包 try/except：embedding 服务挂、Milvus 挂、内容异常 → 保留占位符 + meta 标 unmatched + 记日志，生成流照常完成，占位符由面板手动兜底。
- 任务图库无 `解析成功` 图片 → 全部 unmatched，面板展示手动插入入口。
- 无占位符 → 快速路径直接返回，零成本。
- 跨节点/并发：填充只在主线程 done 分支跑，天然串行，`used_pic_ids` 无锁竞争。

## 第 5 节：测试

### 后端单测（复用现有 mock 模式）

- `parse_placeholders`：`[图：现场]` / `[图:现场]` / 多个 / 无占位符。
- `fill_placeholders`：mock Milvus → 断言替换格式 `![描述](代理URL)`、alt 正确、去重（同图不二次使用）、无候选时保留占位符。
- `search_pictures`：mock `MilvusClient.search` 的 filter 与 topk。
- SSE 集成：done 事件后 content 含图、`picture_auto_meta` 落库。
- `auto-fill-meta` 接口读写。

### 前端

- 面板渲染三态：meta 空 / 有图 / 有 unmatched。
- 替换流程：URL 定位 → 替换 → meta 回写。

### 回归

- 现有 `gallery_search`、media_gallery 18 个测试保持全绿。

## 改动清单

| 文件 | 改动 |
|---|---|
| `backend/media_gallery/auto_fill.py` | 新增：`parse_placeholders` / `fill_placeholders` |
| `backend/media_gallery/utils.py` | 新增 `search_pictures` 检索函数 |
| `backend/media_gallery/urls.py` | 新增 `auto-fill-meta/` 路由 |
| `backend/media_gallery/views/auto_fill_meta.py` | 新增：meta 读写接口 |
| `backend/zhibiao/models.py` | `TaskCatalogueFull.picture_auto_meta` JSONField |
| `backend/zhibiao/views/write_full_content.py` | `done` 分支接入填充；`question_complete` 携带最终内容 |
| `backend/media_gallery/tests/test_auto_fill.py` | 新增单测 |
| `web/src/views/system/documentSet/component/stpeFour.vue` | `question_complete` 覆盖 clientSides.html |
| `web/src/views/system/documentSet/component/stpeFourMenu.vue` | 配图审核按钮 + 面板 + 替换/删除逻辑 |
| `web/src/api/*` | `getTaskAutoFillMeta` / `updateTaskAutoFillMeta` |

## 遗留 / 不做

- 生成中 agent 直接插 URL（方案 V2）不做，保留方案 B 的占位符机制作为填充失败时的兜底。
- 不在图库图片解析率上做门槛：未解析图无法参与匹配，由面板手动兜底。
- 不引入新的向量模型或重新向量化，复用现有 `picture_manage` 集合与 bge 向量。
