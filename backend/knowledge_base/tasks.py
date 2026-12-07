from langchain_community.document_loaders import (
    PyPDFLoader,  # PDF加载
    TextLoader,  # TXT/MD加载
    CSVLoader  # CSV加载
)
from langchain_openai import OpenAIEmbeddings
from langchain_core.documents import Document

from application.celery import app
from celery.exceptions import SoftTimeLimitExceeded
import os
import logging
import hashlib
import tempfile
import unicodedata
from application.settings import EMBEDDING_MODEL_NAME, EMBEDDING_API_KEY, EMBEDDING_MODEL_SERVER
from knowledge_base import client
from knowledge_base.models import KBDocument, KnowledgeBase, KBChunk
from knowledge_base.chunker import ChunkerFactory, FileTypeDetector

logger = logging.getLogger(__name__)


# ===================== 2. MinerU 解析 图片/文字PDF =====================
def parse_pdf_with_mineru(pdf_path):
    """
    调用MinerU远程服务解析PDF（支持图片扫描版+文字版）
    返回提取的纯文本

    Args:
        pdf_path: PDF文件路径
    """
    # 临时输出目录
    output_dir = os.getenv("MINERU_TEMP_DIR", os.path.join(tempfile.gettempdir(), "mineru_temp_output"))
    os.makedirs(output_dir, exist_ok=True)

    try:
        logger.info(f"开始解析PDF: {pdf_path}")
        logger.info("使用 MinerU 云 API 解析")

        # 延迟导入，避免 knowledge_base 对 zhibiao 的启动期强依赖
        from zhibiao.Util.mineru import parse_doc

        # 调用 MinerU 云 API 解析 PDF（parse_doc 直接返回 markdown 文本）
        text = parse_doc(
            pdf_file=pdf_path,
            output_dir=None,
            backend="api",
            p_lang="ch",
        )

        if text:
            logger.info(f"PDF解析成功，文本长度: {len(text)}")
        else:
            logger.error(f"未获取到解析结果: {pdf_path}")
        return text

    except Exception as e:
        error_msg = f"PDF解析失败：{pdf_path}, 错误：{str(e)}"
        logger.error(error_msg, exc_info=True)
        return ""


def load_excel_text(file_path):
    """
    使用 openpyxl 读取 Excel(.xlsx) 文件为纯文本（含所有工作表）

    Args:
        file_path: Excel 文件路径

    Returns:
        str: 提取的纯文本
    """
    import openpyxl
    lines = []
    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                values = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if values:
                    rows.append(' | '.join(values))
            if rows:
                lines.append(f"[{ws.title}]")
                lines.extend(rows)
    finally:
        wb.close()
    return '\n'.join(lines)


# ===================== 3. 加载所有文档（图片PDF+文字PDF+其他格式） =====================
def load_all_documents(file_path):
    text = ""
    # 获取文件扩展名
    file_extension = os.path.splitext(file_path)[1].lower()
    print(file_extension)

    # ====== PDF（图片+文字通用）======
    if file_extension == ".pdf":
        text = parse_pdf_with_mineru(file_path)
        if text:
            print(f"✅ PDF解析成功：{file_path}")

    # ====== DOCX（统一解析服务：mammoth→md，保留标题/表格结构供切块利用；
    # Docx2txtLoader 只出纯文本，表格被拍平、标题层级全丢）======
    elif file_extension == ".docx":
        from application.util.document_parsing import docx_to_markdown
        text = docx_to_markdown(file_path)
        print(f"✅ 加载成功：{file_path}")
    elif file_extension in [".txt", ".md"]:
        text = TextLoader(file_path, encoding="utf-8").load()
        print(f"✅ 加载成功：{file_path}")
    elif file_extension == ".csv":
        text = CSVLoader(file_path, encoding="utf-8").load()
        print(f"✅ 加载成功：{file_path}")
    elif file_extension == ".xlsx":
        # Excel 文件（openpyxl，仅支持 xlsx 格式）
        text = load_excel_text(file_path)
        if text:
            print(f"✅ 加载成功：{file_path}")

    return text


# ===================== 4. 文档分割（使用新的切分策略） =====================
def split_documents(documents, file_type='unknown', chunk_method=None, chunk_config=None):
    """
    使用智能切分策略分割文档

    Args:
        documents: 原始文档内容（字符串或 Document 对象列表）
        file_type: 文件类型 ('tender', 'product', 'history', 'unknown')
        chunk_method: 切分方法（可选，默认根据 file_type 选择）
        chunk_config: 切分配置（可选）

    Returns:
        List[Document]: 分割后的 Document 对象列表
    """
    # 将输入转换为字符串
    if isinstance(documents, list):
        if documents and hasattr(documents[0], 'page_content'):
            # Document 对象列表
            text = '\n\n'.join([doc.page_content for doc in documents])
        else:
            text = '\n\n'.join(str(doc) for doc in documents)
    else:
        text = str(documents)

    if not text.strip():
        return []

    # 使用 ChunkerFactory 创建切分器
    chunker = ChunkerFactory.create(
        file_type=file_type,
        chunk_method=chunk_method,
        config=chunk_config
    )

    # 执行切分
    chunk_results = chunker.chunk(text)

    # 转换为 Document 对象列表
    split_docs = []
    for i, chunk in enumerate(chunk_results):
        doc = Document(
            page_content=chunk.text,
            metadata={
                'chunk_order': i,
                'heading': chunk.heading,
                'level': chunk.level,
                'parent_text': chunk.parent_text,
                'keywords': chunk.keywords,
                'important_keywords': chunk.important_keywords,
                'doc_type': chunk.doc_type,
            }
        )
        split_docs.append(doc)

    return split_docs



# ===================== 5. 向量模型 =====================

# 嵌入模型的最大输入 token 数（bge-large-zh-v1.5 为 512）。
# 留出安全余量以应对 tokenizer 差异，按保守值截断。
EMBEDDING_MAX_TOKENS = 512
# 安全余量：tokenizer 可能添加 [CLS]/[SEP] 等特殊 token，保留少量空间。
_EMBEDDING_SAFETY_MARGIN = 8
# 截断后的有效 token 上限（含特殊 token）
_EMBEDDING_EFFECTIVE_MAX_TOKENS = EMBEDDING_MAX_TOKENS - _EMBEDDING_SAFETY_MARGIN

# Tokenizer 缓存（延迟加载，模块级复用）
_tokenizer = None
_tokenizer_model_name = None


def _get_tokenizer():
    """获取嵌入模型对应的 tokenizer，延迟加载并缓存。

    优先使用 EMBEDDING_MODEL_NAME（本地路径或 HuggingFace 名称）；
    加载失败时回退到 bge-large-zh-v1.5 的公开权重。
    """
    global _tokenizer, _tokenizer_model_name
    if _tokenizer is not None and _tokenizer_model_name == EMBEDDING_MODEL_NAME:
        return _tokenizer

    from transformers import AutoTokenizer

    candidates = [EMBEDDING_MODEL_NAME, "BAAI/bge-large-zh-v1.5"]
    last_err = None
    for name in candidates:
        if not name:
            continue
        try:
            tok = AutoTokenizer.from_pretrained(name, trust_remote_code=True)
            _tokenizer = tok
            _tokenizer_model_name = EMBEDDING_MODEL_NAME
            logger.info(f"成功加载嵌入模型 tokenizer: {name}")
            return tok
        except Exception as e:
            last_err = e
            logger.warning(f"加载 tokenizer 失败 ({name}): {e}")

    raise RuntimeError(f"无法加载嵌入模型 tokenizer，已尝试: {candidates}。最后错误: {last_err}")


def _sanitize_text_for_embedding(text: str) -> str:
    """清洗文本，移除嵌入模型词表外的字符（控制字符、私用区、代理、未分配字符等）。

    bge-large-zh-v1.5 词表较小，PDF/MinerU 解析出的特殊符号、Emoji、
    私用区字符等会被映射到超出词表的 token id，触发 "Token id X is out of vocabulary"。
    """
    if not text:
        return text
    cleaned = []
    for ch in text:
        cat = unicodedata.category(ch)
        # 跳过控制字符、私用区(Co)、代理(Cs)、未分配(Cn)、格式字符(Cf，含 ZWNJ/ZWJ 等)
        if cat.startswith('C'):
            continue
        cleaned.append(ch)
    return ''.join(cleaned)


def _truncate_text_for_embedding(text: str) -> str:
    """将文本截断到嵌入模型允许的最大 token 数以内，避免 400 请求失败。

    使用模型实际 tokenizer 按 token 数截断（而非字符数），解决中文场景下
    512 字符可能超过 512 token 的问题（bge-large-zh-v1.5 的 tokenizer
    对部分字符会产生 >1 token，实测 512 字符 ≈ 541 token）。

    为保证服务端（vLLM）重新 tokenize 后仍符合限制，截断后会再次验证，
    若仍超限则逐步收紧，直到满足要求。
    """
    if not text:
        return text

    try:
        tokenizer = _get_tokenizer()
    except Exception as e:
        # tokenizer 加载失败时回退到保守的字符截断（中文通常 token 数 ≥ 字符数，
        # 按 1 token ≈ 0.8 字符做上界，留出安全余量）
        logger.warning(f"tokenizer 加载失败，回退到字符截断: {e}")
        fallback_chars = int(_EMBEDDING_EFFECTIVE_MAX_TOKENS * 0.8)
        return text[:fallback_chars]

    # 使用与模型一致的 encode 方式（含特殊 token），确保计数与服务端一致
    tokens = tokenizer.encode(text, add_special_tokens=True)
    if len(tokens) <= EMBEDDING_MAX_TOKENS:
        return text

    # 截断到有效上限（保留安全余量），再解码回文本
    # 注意：decode → 服务端 re-tokenize 后 token 数可能略有变化，
    # 因此从较保守的上限开始，逐步收紧直到本地验证通过。
    current_limit = _EMBEDDING_EFFECTIVE_MAX_TOKENS
    while current_limit > 100:
        truncated_tokens = tokens[:current_limit]
        candidate = tokenizer.decode(truncated_tokens, skip_special_tokens=True)
        # 验证：重新 encode 确认 token 数（模拟服务端行为）
        recheck = tokenizer.encode(candidate, add_special_tokens=True)
        if len(recheck) <= EMBEDDING_MAX_TOKENS:
            return candidate
        # 仍超限，收紧 10%
        current_limit = int(current_limit * 0.9)

    # 兜底：直接按字符截断
    fallback_chars = int(EMBEDDING_MAX_TOKENS * 0.8)
    return text[:fallback_chars]


def get_embedding():
    # 替换原有的 OpenAIEmbeddings 初始化
    return OpenAIEmbeddings(
        model=EMBEDDING_MODEL_NAME,  # 传入您部署的模型名称（通常与 --model 一致）
        api_key=EMBEDDING_API_KEY,  # 启动时设置的 api-key
        base_url=EMBEDDING_MODEL_SERVER,  # vLLM 服务地址，注意路径需包含 /v1
        # 关键：默认 tiktoken_enabled=True 时，langchain 会用 cl100k_base 将文本编码成
        # 整数 token id 发给 vLLM，而 vLLM 用 bge 自己的 tokenizer（vocab 21128）解析，
        # 中文映射出的 cl100k id（如 83301/99941）超词表导致 400 "Token id X is out of vocabulary"。
        # 必须关闭 tiktoken，改用 bge 同款 tokenizer 先解码回文本再发送，让服务端自行编码。
        tiktoken_enabled=False,
        tiktoken_model_name="BAAI/bge-large-zh-v1.5",
        # 显式超时，避免 vLLM 挂起时卡在同步 HTTP 调用里被 Celery SIGKILL
        timeout=120,
    )



def _generate_chunk_id(text: str, doc_id: str, chunk_order: int) -> str:
    """
    生成 Chunk ID

    Args:
        text: Chunk 文本
        doc_id: 文档 ID
        chunk_order: Chunk 顺序

    Returns:
        str: 唯一 Chunk ID
    """
    unique_str = f"{doc_id}_{chunk_order}_{text[:50]}"
    return hashlib.md5(unique_str.encode('utf-8')).hexdigest()[:16]


def _save_chunk_metadata(doc, chunk_results, kb):
    """
    保存 Chunk 元数据到数据库

    Args:
        doc: KBDocument 实例
        chunk_results: 切分结果列表
        kb: KnowledgeBase 实例
    """
    chunk_objects = []
    # 循环外复用切分器实例（避免每个 chunk 重复创建）
    token_chunker = ChunkerFactory.create('token')

    for i, chunk in enumerate(chunk_results):
        chunk_id = _generate_chunk_id(chunk.text, str(doc.id), i)

        # 判断是否有父子关系（与 Milvus 侧 mom_id/root_id 语义保持一致）
        parent_id = None
        if hasattr(chunk, 'parent_id') and chunk.parent_id:
            parent_id = chunk.parent_id
        elif hasattr(chunk, 'parent_text') and chunk.parent_text:
            # 通过父文本生成 parent_id
            parent_id = hashlib.md5(chunk.parent_text[:100].encode('utf-8')).hexdigest()[:16]

        # 处理 keywords
        keywords = chunk.keywords if hasattr(chunk, 'keywords') else []
        important_keywords = chunk.important_keywords if hasattr(chunk, 'important_keywords') else []

        chunk_obj = KBChunk(
            document=doc,
            chunk_id=chunk_id,
            parent_id=parent_id,
            root_id=parent_id or "",  # 与 Milvus 一致：子块为家族哈希，父块/普通块为空
            chunk_order=i,
            level=chunk.level if hasattr(chunk, 'level') else 0,
            heading=chunk.heading if hasattr(chunk, 'heading') else '',
            keywords=keywords,
            important_keywords=important_keywords,
            tags=[],
            token_count=token_chunker.num_tokens(chunk.text),
            milvus_doc_id=str(doc.id),  # 与 Milvus 记录中的 doc_id 字段保持一致
        )
        chunk_objects.append(chunk_obj)

    # 批量创建
    if chunk_objects:
        KBChunk.objects.bulk_create(chunk_objects, ignore_conflicts=True)
        logger.info(f"已保存 {len(chunk_objects)} 个 Chunk 元数据")


def _update_progress(doc, progress, status):
    """统一回写文档解析进度与状态（前端列表接口读取 parse_status/parse_progress 实时显示）"""
    if doc.parse_progress != progress or doc.parse_status != status:
        doc.parse_progress = progress
        doc.parse_status = status
        doc.save(update_fields=['parse_progress', 'parse_status'])


def _process_document_pipeline(self, doc, kb, file_path):
    """
    文档处理公共流程：加载文档 -> 智能切分 -> 批量向量化 -> Milvus 入库

    异常向上抛出，由调用方（celery 任务）负责状态回写与重试。
    """
    # 更新任务状态 + 文档进度（前端列表实时可见）
    self.update_state(state='PROCESSING', meta={'progress': 0, 'status': '开始处理文档'})
    _update_progress(doc, 0, '正在处理中...')

    # 加载文档内容
    docs = load_all_documents(file_path)
    if not docs:
        print("❌ 未加载到任何文档")
        _update_progress(doc, 0, '文档加载失败')
        return

    # 获取文件名用于类型检测
    file_name = os.path.basename(file_path)

    # 自动检测文件类型
    file_type = FileTypeDetector.detect(file_name, str(docs))
    suggested_method = FileTypeDetector.get_suggested_chunk_method(file_type)

    # 更新文档的文件类型
    doc.file_type = file_type
    doc.chunk_method = suggested_method
    doc.save(update_fields=['file_type', 'chunk_method'])

    # 使用智能切分策略
    split_docs = split_documents(
        docs,
        file_type=file_type,
        chunk_method=suggested_method
    )

    self.update_state(state='PROCESSING', meta={'progress': 20, 'status': '正在进行文档切片'})
    _update_progress(doc, 20, '切片完成，正在准备向量化')
    embedding = get_embedding()

    # 保存 Chunk 元数据（用于父子关系管理）
    from knowledge_base.chunker.base_chunker import ChunkResult
    chunk_results = []
    for i, split_doc in enumerate(split_docs):
        chunk_result = ChunkResult(
            text=split_doc.page_content,
            heading=split_doc.metadata.get('heading', ''),
            level=split_doc.metadata.get('level', 0),
            parent_text=split_doc.metadata.get('parent_text', ''),
            keywords=split_doc.metadata.get('keywords', []),
            important_keywords=split_doc.metadata.get('important_keywords', []),
            chunk_order=i,
        )
        chunk_results.append(chunk_result)

    # 保存元数据到数据库
    _save_chunk_metadata(doc, chunk_results, kb)

    # 准备插入 Milvus 的数据
    data = []
    texts = [split_doc.page_content for split_doc in split_docs]

    # 批量向量化（分批处理，每批最多32个以符合API限制）
    self.update_state(state='PROCESSING', meta={'progress': 35, 'status': '正在进行批量向量化'})
    batch_size = 32
    vectors = []
    for batch_start in range(0, len(texts), batch_size):
        batch_end = min(batch_start + batch_size, len(texts))
        batch_texts = [_truncate_text_for_embedding(_sanitize_text_for_embedding(t)) for t in texts[batch_start:batch_end]]
        # DEBUG: 记录截断后的 token 数，排查 400 问题
        try:
            _dbg_tok = _get_tokenizer()
            _dbg_lens = [len(_dbg_tok.encode(t, add_special_tokens=True)) for t in batch_texts]
            logger.info(f"[embed-debug] batch {batch_start}-{batch_end}: token counts = {_dbg_lens}")
        except Exception as _dbg_e:
            logger.warning(f"[embed-debug] token count debug failed: {_dbg_e}")
        batch_vectors = embedding.embed_documents(batch_texts)
        vectors.extend(batch_vectors)
        print(f"✅ 向量化进度：{batch_end}/{len(texts)}")
        vec_progress = 35 + int(40 * batch_end / len(texts))
        self.update_state(state='PROCESSING', meta={'progress': vec_progress, 'status': f'向量化中：{batch_end}/{len(texts)}'})
        _update_progress(doc, vec_progress, f'向量化中：{batch_end}/{len(texts)}')

    for i, (split_doc, vector) in enumerate(zip(split_docs, vectors)):
        # 构建数据记录
        heading_raw = split_doc.metadata.get('heading') or ''
        heading_bytes = heading_raw.encode('utf-8')
        if len(heading_bytes) > 512:
            heading_truncated = heading_bytes[:512].decode('utf-8', errors='ignore')
        else:
            heading_truncated = heading_raw
        record = {
            "data_vector": vector,
            "data_text": split_doc.page_content,
            "doc_id": str(doc.id),
            "metadata": "",  # 保留字段，向后兼容
            "chunk_order": i,
            "heading": heading_truncated,
            "level_int": int(split_doc.metadata.get('level') or 0),
        }

        # 建立父子关系（与 ParentChildRetriever 的查询契约一致）：
        # - 子块（有父文本）：mom_id = root_id = md5(父文本[:100])，检索时按家族哈希定位父块
        # - 父块/普通块：mom_id = md5(自身文本[:100])，root_id 为空，可被检索直接命中
        parent_text = split_doc.metadata.get('parent_text', '')
        if parent_text:
            family_id = hashlib.md5(parent_text[:100].encode('utf-8')).hexdigest()[:16]
            record["mom_id"] = family_id
            record["root_id"] = family_id
        else:
            record["mom_id"] = hashlib.md5(
                split_doc.page_content[:100].encode('utf-8')).hexdigest()[:16] if split_doc.page_content else ""
            record["root_id"] = ""

        # 添加关键词
        keywords = split_doc.metadata.get('keywords', [])
        record["keywords"] = ','.join(keywords) if keywords else ""

        important_kwd = split_doc.metadata.get('important_keywords', [])
        record["important_kwd"] = ','.join(important_kwd) if important_kwd else ""

        # 添加标签关键词
        tags = split_doc.metadata.get('tags', [])
        record["tag_kwd"] = ','.join(tags) if tags else ""

        data.append(record)

        # 进度接续向量化阶段（75→85），保证单调递增不回退
        progress = int(75 + ((i + 1) / len(split_docs)) * 10)
        if (i + 1) % 50 == 0 or i == len(split_docs) - 1:
            _update_progress(doc, progress, f'已完成：{progress}%')
            print(f"✅ 文档已切片：{i + 1}/{len(split_docs)}")
            self.update_state(state='PROCESSING',
                              meta={'progress': progress, 'status': '正在进行切片存储'})

    # 批量插入 Milvus
    self.update_state(state='PROCESSING', meta={'progress': 90, 'status': '正在插入向量数据库'})
    _update_progress(doc, 90, '正在写入向量库...')
    client.insert(
        collection_name=kb.milvus_collection_name,
        data=data
    )

    self.update_state(state='PROCESSING',
                      meta={'progress': 100, 'status': '知识库构建完成'})
    print(f"\n🎉 知识库构建完成！共 {len(split_docs)} 个文本块")
    _update_progress(doc, 100, '解析成功')


@app.task(bind=True, time_limit=600, soft_time_limit=500)
def async_process_document(self, doc_id, file_path, kb_id):
    """异步处理文档：文档切片存储到Milvus向量库中（使用智能切分策略）"""
    try:
        doc = KBDocument.objects.get(id=doc_id)
        kb = KnowledgeBase.objects.get(id=kb_id)
    except (KBDocument.DoesNotExist, KnowledgeBase.DoesNotExist):
        logger.warning(f"文档或知识库不存在，任务终止: doc_id={doc_id}, kb_id={kb_id}")
        return

    # 防并发重复处理：已有任务正在执行时跳过
    if doc.parse_status == '正在处理中...':
        logger.info(f"文档 {doc_id} 正在处理中，跳过重复触发")
        return

    try:
        _process_document_pipeline(self, doc, kb, file_path)
    except SoftTimeLimitExceeded:
        error_msg = f"文档处理超时（超过{500}秒），任务被中断"
        logger.error(error_msg)
        _update_progress(doc, doc.parse_progress, '处理超时')
    except Exception as e:
        error_msg = f"文档解析失败: {e}"
        logger.error(error_msg, exc_info=True)
        _update_progress(doc, doc.parse_progress, '解析失败')
        # 本任务未开启 autoretry_for：业务解析错误重试也是同样的错，
        # 且重试会把刚写入的"解析失败"覆盖回"正在处理中..."。
        # 失败后由用户在前端点"重新解析"手动触发。
        # raise 仅让 Celery 把任务标记为 FAILURE；不要手动 update_state(state='FAILURE')，
        # 否则 Celery 解析 result backend meta 时缺 exc_type 会报 ValueError。
        raise


@app.task(bind=True, time_limit=600, soft_time_limit=500)
def reparse_document(self, doc_id, kb_id):
    """异步处理文档：重新解析文档（使用智能切分策略）"""
    try:
        doc = KBDocument.objects.get(id=doc_id)
        kb = KnowledgeBase.objects.get(id=kb_id)
    except (KBDocument.DoesNotExist, KnowledgeBase.DoesNotExist):
        logger.warning(f"文档或知识库不存在，任务终止: doc_id={doc_id}, kb_id={kb_id}")
        return

    # 防并发重复处理：已有任务正在执行时跳过
    if doc.parse_status == '正在处理中...':
        logger.info(f"文档 {doc_id} 正在处理中，跳过重复触发")
        return

    file_path = str(doc.file.path) if hasattr(doc.file, 'path') else str(doc.file)

    try:
        # 删除旧数据（Milvus 向量 + KBChunk 元数据），失败时抛出进入 except 分支写"解析失败"
        client.delete(collection_name=kb.milvus_collection_name, filter=f"doc_id == '{doc.id}'")
        KBChunk.objects.filter(document=doc).delete()

        # 复用公共处理管线：状态回写/加载/切分/元数据重建/向量化/Milvus 入库
        _process_document_pipeline(self, doc, kb, file_path)

    except SoftTimeLimitExceeded:
        error_msg = f"文档重新解析超时（超过{500}秒），任务被中断"
        logger.error(error_msg)
        _update_progress(doc, doc.parse_progress, '处理超时')
    except Exception as e:
        error_msg = f"文档解析失败：{e}"
        logger.error(error_msg, exc_info=True)
        _update_progress(doc, doc.parse_progress, '解析失败')
        # 本任务未开启 autoretry_for：业务解析错误重试也是同样的错，
        # 且重试会把刚写入的"解析失败"覆盖回"正在处理中..."。
        # 失败后由用户在前端点"重新解析"手动触发。
        # raise 仅让 Celery 把任务标记为 FAILURE；不要手动 update_state(state='FAILURE')，
        # 否则 Celery 解析 result backend meta 时缺 exc_type 会报 ValueError。
        raise
