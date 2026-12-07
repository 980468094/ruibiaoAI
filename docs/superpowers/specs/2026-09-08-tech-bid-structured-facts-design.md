# 设计:技术标「基础信息」确定性注入 + RAG 检索质量修复

日期:2026-09-08
状态:已获用户认可(2026-09-09, §8 按默认走)

## 1. 目标与背景

写技术标时,大量「基础信息模型」(注册资本、资质证书、业绩、专利、荣誉、财务、人员等)未被精确取到,正文要么空着、要么乱填。根因是**技术标路径没有像商务标那样接入资信库结构化数据的确定性查询,而把这些「有唯一正确答案」的硬事实交给了 RAG 语义检索去"撞"**;同时 RAG 本身检索质量有三处硬伤,材料一多就更不准。

本设计 = 方案 A(分层路由:每个信息点绑定唯一数据源)+ 商务标已验证的确定性资信工具模式复制到技术标 + 修复 RAG 三处检索硬伤。TencentDB 记忆代理**保持现状,只做跨章会话上下文,不作为事实来源**。

## 2. 范围

**做:**
- 技术标 agent 链路挂上资信确定性查询工具(query_company_basic / query_qualifications / query_performance / query_patents / query_honors / query_finance,复用现有 query_staff)
- 技术标 stream 模式阶段1 材料组装从「只拉人员」扩为「按节点类型拉所需硬事实」,确定性注入 user prompt(与商务标 digest 同构)
- 资信各工具补 `query_*_text` 确定性直查包装(staff_tools 已有同名先例),供 stream 阶段1 不经 LLM 直取文本
- RAG 三处修复:接入 `reranker.py`(BM25)排序;检索按节点类型/文档 `file_type`/`kb_type` 过滤;提升关键词权重(纯向量 → 混合加权)
- 检索结果加「引用来源」约束:模型可改写引用内容,但不得编造具体数字/证书编号/有效期

**不做(留后续):**
- 企业模板库(BusinessTemplate)按 node_type 重组 / 「基础信息模型」做成结构化填槽模板库(方案 C,本次不启动)
- 正文树按 node_type 改造(依赖 classifier 的落地,本次只消费 classifier 结果)
- 关键词检索从 Milvus `like` 换成 ES/Infinity 等专用全文引擎(代码注释已指出方向,属独立工程)

## 3. 关键架构决策(已获用户认可)

### 3.1 技术标接资信硬事实:两条路都改 ✅
非 stream agent 链路挂 `query_*` 工具;stream 两阶段链路阶段1 扩为按节点类型确定性注入。两条路都覆盖,不留旧链路"只能靠 RAG 猜"的口子。

### 3.2 RAG 修复:三项都修 ✅
接 reranker + 按 node_type/doc_type/kb_type 过滤 + 调高关键词权重。

## 4. 技术方案

### 4.1 模块 1:资信工具加确定性直查文本函数

各 copilot 工具(`company_tools/qualification_tools/performance_tools/patent_tools/honor_tools/finance_tools`)的 `_do_query` 均已返回 `ToolResult.text_result_for_llm`。仿 `staff_tools.py:82 query_staff_text` 给每个工具补一个模块级函数:

```python
def query_qualifications_text(company_id: int, q_type: Optional[str] = None) -> str:
    """同步直查企业资质文本(供两阶段写作阶段1 材料组装直调,不经 copilot 工具层)。"""
    result = _do_query(company_id, q_type)
    return getattr(result, "text_result_for_llm", "") or ""
```

覆盖:company_basic / qualifications / performance / patents / honors / finance。

### 4.2 模块 2:技术标 agent 链路挂资信工具(非 stream)

`tech_tools.py create_tech_tools(collection_names, gallery_id)` 增加参数或新工厂 `create_tech_tools_full(collection_names, gallery_id, company_id)`:
- 保留 `search_knowledge`、`query_gallery_images`
- 当 `company_id` 存在时,append 六个资信查询工具(+ 已有 `query_staff`)
- system prompt 加指令:「用 query_* 工具获取企业资信数据(资信库ID: xxx),禁止编造;查不到标 [待补充]」(措辞抄 `copilot_writer._build_system_prompt`)

调用点 `copilot_tech_writer.py` 传参处同步传入 `company_id`(现仅传 title/context/collections)。

### 4.3 模块 3:技术标 stream 阶段1 确定性注入(默认两阶段链路)

`copilot_tech_writer._run_stream_write` 目前只调 `_collect_staff_section`。扩展为按节点类型取硬事实:

1. `write_full_content.py` questions 组装时,为技术标节点加 `node_type` 字段(调用 `tender_node_classifier.classify_node_type(title, results)`)。
2. `copilot_tech_writer` 新增 `_collect_credit_sections(company_id, node_type)`:
   - qualification → `query_qualifications_text` + `query_company_basic_text`
   - performance → `query_performance_text`
   - personnel → `query_staff_text`(含证书)
   - patents → `query_patents_text`;honors → `query_honors_text`;management → staff + qualifications
   - technical/other → 不强取硬事实(走 L2 知识库预取)
3. 拼接为 `## 企业资信材料(已查询,可直接采用)` 段,注入 user prompt(与商务标 `copilot_writer.py:685` digest 注入同构)。
4. stream system prompt 增补:「已随材料提供企业硬事实,未提供的标 [待补充],不得编造资质/业绩/证书编号/有效期」。

### 4.4 模块 4:RAG 检索三处修复

**4.4.1 接入 reranker(BM25)**
- `hybrid_search.py HybridSearcher.search` 末尾,在向量+关键词融合排序后再过一道 `BM25Reranker().rerank(query_text, fused_results)`(或直接以 `final_score` 排序)。选择:接入点放在 `search_service.kb_semantic_search` 与 `tech_tools._handle_search_knowledge` 共用的底层(`HybridSearcher.search` 内),一处修复全链收益。
- 删除/保留 `reranker.py` 旧 `Reranker` 类不做强求,新逻辑统一用 `BM25Reranker`。

**4.4.2 检索后按文档类型过滤**
- **关键约束**:Milvus 集合 schema 及 insert record(`tasks.py:497-505`)只落 `doc_id`(= KBDocument PK),**未落 `file_type`/`kb_id` 等可过滤标量**,且集合 `enable_dynamic_field` 已开启但旧数据无法补字段(需重入库)。因此**不能靠 Milvus filter 做 doc_type 过滤**。
- 采用**检索后丢弃(post-retrieval drop)**:检索结果每条已带 `doc_id`(KBDocument PK),用 Django `KBDocument.objects.filter(pk__in=doc_ids)` 一次查出 `{pk: file_type}`,technical 节点把 `file_type == 'tender'`(标书全文)的结果剔除;其余节点类型本就不走 RAG(模块 3 确定性取数)。
- 位置:`search_service.kb_semantic_search` / `tech_tools._handle_search_knowledge` 返回 top_k 结果前做剔除(结果集小,top_k*3 级别,开销可忽略)。Django 查询用 `sync_to_async`(thread)内执行,与 `close_old_connections` 处理一致。
- collection 隔离:检索仍限定 `task_obj.knowledges_name_*` 选中的集合(现状),保持。

**4.4.3 权重调整**
- `HybridSearcher` 默认 `vector_weight=0.95 / term_weight=0.05` → 调整为 0.7 / 0.3(关键词召回提高)。该常数在 `search_service`/`tech_tools` 共用底层,一处调整全链生效。

**4.4.4 引用来源约束**
- 检索结果格式(`_format_knowledge_results`)已带「文档ID + 第N块」;prompt 增补:「引用知识库内容可改写润色,但不得自行编造其中的具体数字、证书编号、有效期等事实性信息;未在材料中出现的具体事实一律不写或标 [待补充]」。

## 5. 影响面与改动点清单

| 文件 | 改动 |
|---|---|
| `copilot_tools/company_tools.py` | + `query_company_basic_text` |
| `copilot_tools/qualification_tools.py` | + `query_qualifications_text` |
| `copilot_tools/performance_tools.py` | + `query_performance_text` |
| `copilot_tools/patent_tools.py` | + `query_patents_text` |
| `copilot_tools/honor_tools.py` | + `query_honors_text` |
| `copilot_tools/finance_tools.py` | + `query_finance_text` |
| `copilot_tools/tech_tools.py` | `create_tech_tools` 增 company_id 分支挂资信工具;`_format_knowledge_results` 来源约束提示 |
| `copilot_tools/kb_prefetch.py` / `write_full_content.py` | questions 带 `node_type`;技术标检索按类型过滤/来源约束进 prompt |
| `copilot_tech_writer.py` | agent 链路挂工具;stream 阶段1 `_collect_credit_sections`;system prompt 硬事实约束 |
| `knowledge_base/retrieval/hybrid_search.py` | reranker 接入;权重 0.7/0.3 |
| 检索过滤传参处 | `search_service.kb_semantic_search` / `tech_tools._handle_search_knowledge` 传 doc_type filter |

## 6. 测试

- 每个 `query_*_text`:直查返回文本、资信库不存在返回提示(仿 test_copilot_tools)
- `create_tech_tools(company_id=…)`:返回工具集含 6 个资信工具;company_id 为空不含
- `_collect_credit_sections`:按 node_type 返回对应文本段;无 company_id / 查无返回空串,不抛错
- classifier → node_type → 注入段映射(technical/other 不强取)
- RAG:reranker 接入后 top-k 仍降序且含 final_score;doc_type 过滤后 tender 文档不进 technical 节点结果;旧 retrieval 测试不回归

## 7. 迁移/回滚

- 全部为增量改动;stream 默认链路本就容错(取数失败跳过注入,如 `_collect_staff_section` 已做的 try/except)
- 无数据迁移;`query_*_text` 纯新增。回滚:关掉注入开关或 revert 对应文件即可,不影响存量已写正文。

## 8. 决策(2026-09-09 按默认走,已定)

- **reranker 接入点**:放 `HybridSearcher.search` 内(一处全链,`search_service` 与 `tech_tools` 同时受益)。
- **关键词权重**:做成环境变量 `HYBRID_TERM_WEIGHT`(默认 0.3)/ `HYBRID_VECTOR_WEIGHT`(默认 0.7),settings 读取,避免上线后调参改代码。
- **`query_*_text`**:仿 staff_tools 散在各工具模块内(改动最小,与现状一致),不新开集中模块。
- **technical 节点**:默认不强取硬事实(走 L2 知识库预取),避免 prompt 膨胀;后续若发现技术章常空资质类信息,再追加"technical → company_basic 概要"。
- **doc_type 过滤范围**:只剔除 `file_type=='tender'`(标书全文),product/history 保留(产品资料/历史方案正是技术论述要参考的)。
