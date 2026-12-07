import copy
import datetime
import logging
import re
from collections import defaultdict
import os
import subprocess
from pathlib import Path
from docx import Document
from docx.shared import Pt, RGBColor, Cm, Emu
from docx.oxml.ns import qn
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import parse_xml, OxmlElement

from application.settings import MEDIA_ROOT
from credit_library.services.docx_to_html import looks_like_html
from zhibiao.Util.material_resolver import MaterialContext, resolve_content_images

logger = logging.getLogger(__name__)


def build_hierarchy(items):
    """
    构建目录层级结构
    :param items: 原始数据列表
    :return: (children_map, root_ids) 层级结构字典和根节点ID列表
    """
    # 按parent_id分组
    children_map = defaultdict(list)
    for item in items:
        children_map[item['parent_id']].append(item)

    # 对每个父节点下的子节点按sort_order排序
    for parent_id in children_map:
        children_map[parent_id].sort(key=lambda x: x['sort_order'])

    # 获取所有根节点ID（parent_id为None的节点）
    root_ids = [item['id'] for item in children_map[None]]

    return children_map, root_ids


def remove_markdown_headers(md_text):
    """
    去除 Markdown 文本中的标题符号（行首的井号及空格）
    保留标题文本内容，同时避免影响代码块和内联代码
    """
    # 处理 ATX 风格标题（行首的 # 及空格）
    pattern = r'^(\s{0,3})(#{1,6}\s+)'
    result = re.sub(pattern, '\n', md_text, flags=re.MULTILINE)

    return result


def remove_markdown_dividers(md_text):
    """
    删除 Markdown 文本中的分隔符（---）
    保留其他内容，包括代码块中的分隔符
    """
    # 匹配单独的分隔符行（前后可以有空格）
    pattern = r'^\s*[-]{3,}\s*$'
    result = re.sub(pattern, '', md_text, flags=re.MULTILINE)

    # 删除连续的空行（可选，使输出更整洁）
    result = re.sub(r'\n{3,}', '\n\n', result)

    return result.strip()


def generate_markdown(children_map, root_ids=None, level=0, ctx=None):
    """
    生成Markdown目录结构
    :param children_map: 层级结构数据
    :param root_ids: 根节点ID列表
    :param level: 当前层级
    :param ctx: 材料解析上下文（MaterialContext），不传则自动创建
    :return: Markdown字符串
    """
    if ctx is None:
        ctx = MaterialContext()

    if root_ids is None:
        # 自动查找所有根节点
        root_ids = [item['id'] for item in children_map[None]]

    markdown = ""

    for root_id in root_ids:
        # 查找当前节点
        node = None
        for parent_id in children_map:
            for item in children_map[parent_id]:
                if item['id'] == root_id:
                    node = item
                    break
            if node:
                break

        if not node:
            continue

        # 添加标题到Markdown
        title = node['catalogue_title'] or node['title']
        markdown += f"{'#' * (level + 1)} {title}\n\n"

        # 添加内容（如果有）
        if node.get('content'):
            print(node['content'])
            tmp_content = add_empty_line_after_paragraphs(node['content'])  # 添加换行符
            tmp_content = re.sub(r'^(\s*)([*+\-]|\d+[\.)])\s+', r'\1\2', tmp_content,
                                 flags=re.MULTILINE)  # 替换列表项的项目符号，匹配行首为 - ，* ，+ ，1. ，1) 的情况
            tmp_content = re.sub(r'\((\d+)\)\s+', r'（\1）', tmp_content)  # 正则匹配：(数字) 格式的英文括号，替换成 （数字）
            tmp_content = resolve_content_images(tmp_content, ctx, title)  # 材料链接→本地绝对路径（PDF 现场转图）
            # HTML 内容跳过 markdown 标题剥离(避免误伤 # 开头行,如颜色码/HTML 注释)
            if not looks_like_html(node.get('content') or ''):
                tmp_content = remove_markdown_headers(tmp_content)  # 删除标题符号
            tmp_content = remove_markdown_dividers(tmp_content)  # 删除分隔符
            tmp_content = convert_table(tmp_content)   # 将html表格转换成markdown表格
            tmp_content = replace_dash_with_dot(tmp_content)  # 替换破折号为点
            markdown += f"{tmp_content}\n\n"

        # 递归添加子节点
        children_markdown = generate_markdown(children_map,
                                              [child['id'] for child in children_map.get(root_id, [])],
                                              level + 1, ctx)
        markdown += children_markdown

    return markdown


def add_empty_line_after_paragraphs(markdown_text):
    """
    在markdown文本的每个段落后面添加一个空行

    参数：
        markdown_text: str - 输入的markdown文本

    返回：
        str - 处理后的markdown文本，每个段落后面都有一个空行
    """
    # 将文本按行分割
    lines = markdown_text.strip().split('\n')
    result = []
    table_content = ''
    for i, line in enumerate(lines):
        # 添加当前行
        if line.startswith('|'):
            table_content += line + '\n'
            continue
        elif table_content:
            # 如果当前行不是表格内容，则将表格内容添加到结果中
            result.append(table_content)
            table_content = ''
            result.append(line)
        else:
            result.append(line)

        # 检查是否需要在当前行后添加空行
        # 如果当前行不是空行，且下一行也不是空行，则添加一个空行
        if i < len(lines) - 1:
            current_line_empty = line.strip() == ''
            next_line_empty = lines[i + 1].strip() == ''

            # 只有当前行非空且下一行也非空时，才添加空行
            if not current_line_empty and not next_line_empty:
                result.append('')
    # 确保最后一行后也有一个空行
    if result and result[-1].strip() != '':
        result.append('')

    # 将处理后的行重新组合成文本
    return '\n'.join(result)


def html_table_to_markdown(html_table_str, repeat_colspan=True):
    """
    将HTML表格字符串转换为Markdown表格

    参数:
        html_table_str: HTML表格字符串
        repeat_colspan:
            - True: colspan内容重复填充（如"标题"在所有列重复显示）
            - False: colspan内容只显示在第一列，其他列为空（更像分组标题）

    返回:
        Markdown表格字符串
    """
    # 更灵活地提取所有<tr>行（允许标签内有任意属性和空格）
    rows = re.findall(r'<tr\b[^>]*>(.*?)</tr>', html_table_str, re.DOTALL)

    if not rows:
        return html_table_str

    # 提取所有<td>内容（改进正则，更宽松的匹配）
    table_data = []
    for row in rows:
        # 匹配<td>或<th>，处理colspan和rowspan，允许任意属性
        cell_pattern = r'<(?:td|th)\b[^>]*(?:colspan=["\']?(\d+)["\']?)?[^>]*>(.*?)</(?:td|th)>'
        cells = []
        for match in re.finditer(cell_pattern, row, re.DOTALL):
            colspan = match.group(1)
            content = match.group(2).strip()

            # 处理colspan
            if colspan:
                repeat = int(colspan)
            else:
                repeat = 1

            # 重复单元格内容（或只在第一列显示）
            if repeat_colspan:
                for _ in range(repeat):
                    cells.append(content)
            else:
                # 只在第一列显示内容，其他列为空
                cells.append(content)
                for _ in range(repeat - 1):
                    cells.append('')

        if cells:
            table_data.append(cells)

    if not table_data:
        return html_table_str

    # 计算最大列数
    num_cols = max(len(row) for row in table_data)

    # 构建Markdown表格
    md_lines = []

    for i, row in enumerate(table_data):
        # 填充空单元格使行长度一致
        while len(row) < num_cols:
            row.append('')

        # 转义管道符
        escaped_row = [cell.replace('|', '\\|') for cell in row]
        md_line = '| ' + ' | '.join(escaped_row) + ' |'
        md_lines.append(md_line)

        # 添加分隔线（在第一行后）
        if i == 0:
            separator = '| ' + ' | '.join(['---'] * num_cols) + ' |'
            md_lines.append(separator)

    return '\n'.join(md_lines)


def convert_table(text):
    """

    """
    # 识别HTML表格并转换
    pattern = r'<table\b[^>]*>(.*?)</table>'

    def replace_table(match):
        html_table = match.group(0)
        return html_table_to_markdown(html_table, repeat_colspan=False)

    text = re.sub(pattern, replace_table, text, flags=re.DOTALL)
    return text


def replace_dash_with_dot(text):
    """
    检测并替换文本中以 "- " 开头的内容为 Word 兼容的圆点符号 "·"
    :param text: 输入文本（如 Markdown 内容）
    :param match_indent: 是否匹配缩进后的 "- "（True=匹配任意缩进，False=仅匹配行首无缩进的 "- "）
    :return: 替换后的文本
    """
    # 仅匹配行开头无缩进的 "- "
    pattern = r'^-\s'

    # 执行替换：re.M 开启多行模式，让 ^ 匹配每行开头而非整个文本开头
    # 替换为：缩进（保留原有缩进） + · + 空格
    def replace_func(match):
        # 获取匹配到的内容（如 "  - "），提取其中的缩进部分（空格/制表符）
        indent_part = re.match(r'^\s*', match.group()).group()
        # 返回：原有缩进 + · + 空格
        return f"{indent_part}· "

    # 执行正则替换
    replaced_text = re.sub(pattern, replace_func, text, flags=re.M)
    return "\n" + replaced_text


# 📄 样式美化函数
# ============================

def set_table_borders(table):
    tbl = table._element
    tblPr = tbl.tblPr

    # 清除旧样式（可能导致边框无效）
    for el in tblPr.findall(qn('w:tblStyle')):
        tblPr.remove(el)

    # ✅ 删除旧边框（不带 namespaces 参数）
    for b in tbl.xpath(".//w:tblBorders"):
        b.getparent().remove(b)

    # 重新定义新的边框样式（加粗一些以确保可见）
    tblBorders = parse_xml(r"""
        <w:tblBorders xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:top w:val="single" w:sz="4" w:space="0" w:color="000000"/>
            <w:left w:val="single" w:sz="4" w:space="0" w:color="000000"/>
            <w:bottom w:val="single" w:sz="4" w:space="0" w:color="000000"/>
            <w:right w:val="single" w:sz="4" w:space="0" w:color="000000"/>
            <w:insideH w:val="single" w:sz="4" w:space="0" w:color="000000"/>
            <w:insideV w:val="single" w:sz="4" w:space="0" w:color="000000"/>
        </w:tblBorders>
    """)
    tblPr.append(tblBorders)


TWIPS_PER_CM = 567.0  # 1cm = 567 twips（1 twip = 1/1440 英寸）
DEFAULT_USABLE_WIDTH_CM = 15.0  # A4 21cm - 左3 - 右3


def _usable_width_cm(doc):
    """文档正文节的版心宽度（cm）＝页宽 - 左边距 - 右边距。

    pandoc 表格的默认网格宽（7920twips≈13.97cm）与页面版心无关，
    必须先拿到版心宽度才能把表格撑满。取不到时回退 15cm（A4+3cm边距）。
    """
    try:
        section = doc.sections[0]
        usable_emu = (
            section.page_width - section.left_margin - section.right_margin
        )
        usable_cm = usable_emu / 360000.0  # 1cm = 360000 EMU
    except Exception:
        return DEFAULT_USABLE_WIDTH_CM
    if not usable_cm or usable_cm <= 1:
        return DEFAULT_USABLE_WIDTH_CM
    return usable_cm


def _distribute_column_widths(grid_cols, total_twips):
    """按现有列宽比例，把各列宽度整体缩放到 total_twips（返回 twips 列表）。

    保持原有列宽比例（pandoc 生成的表格各列等宽）比重新平均分配更可预测，
    不会让"序号"这类窄列突然与正文列一样宽。
    """
    n = len(grid_cols)
    if not n:
        return []

    raw = []
    for col in grid_cols:
        try:
            raw.append(int(col.get(qn('w:w')) or 0))
        except (TypeError, ValueError):
            raw.append(0)
    base = sum(raw)
    if base <= 0:
        raw = [1] * n
        base = n

    widths = [max(1, int(round(w * total_twips / base))) for w in raw]
    # 消除取整误差，保证各列之和恰好等于版心宽度（否则表格会差几 twip 不顶边）
    widths[-1] = max(1, widths[-1] + (total_twips - sum(widths)))
    return widths


# tblPr 子元素的 OOXML schema 顺序（Word 对顺序敏感，乱序可能触发"文档需要修复"）
_TBLPR_TAG_ORDER = (
    'w:tblStyle', 'w:tblpPr', 'w:tblOverlap', 'w:bidiVisual',
    'w:tblStyleRowBandSize', 'w:tblStyleColBandSize', 'w:tblW', 'w:jc',
    'w:tblCellSpacing', 'w:tblInd', 'w:tblBorders', 'w:shd', 'w:tblLayout',
    'w:tblCellMar', 'w:tblLook', 'w:tblCaption', 'w:tblDescription',
    'w:tblPrChange',
)


def _reorder_tblPr(tblPr):
    """按 schema 顺序重排 tblPr 子元素（稳定排序，未知元素保持原相对位置排最后）。"""
    rank = {qn(tag): i for i, tag in enumerate(_TBLPR_TAG_ORDER)}
    fallback = len(_TBLPR_TAG_ORDER)
    ordered = sorted(list(tblPr), key=lambda el: rank.get(el.tag, fallback))
    for el in ordered:
        tblPr.append(el)  # lxml 的 append 会移动已有节点，从而实现重排


def set_table_full_width(table, usable_width_cm):
    """把表格宽度统一撑满版心（左右顶到页面两端）。

    pandoc 生成的表格是 ``tblW=auto`` + 等宽 ``tblGrid``（总宽固定 7920twips
    ≈ 13.97cm，与页面版心无关），Word 打开后还会按内容自适应——所以表格普遍
    比版心窄、且各表宽窄不一（内容少的表更窄）。这里统一改写为：

    - ``tblLayout=fixed``：关闭按内容自适应，宽度以网格为准
    - ``tblW=pct 5000``：首选宽度 100% 版心（边距变化时仍自适应）
    - ``tblGrid``：保持原列宽比例，整体缩放到版心宽度
    - ``tblInd=0``：去掉表格缩进（有缩进会顶不到左边界）
    - 同步各行 ``tcW``（含 gridSpan 合并单元格），避免单元格宽度与网格冲突
    """
    tbl = table._element
    tblPr = tbl.tblPr
    total_twips = int(round(usable_width_cm * TWIPS_PER_CM))

    # 1. 关闭自动适应：python-docx 会写入/更新 w:tblLayout type="fixed"
    table.autofit = False

    # 2. 首选宽度 = 版心 100%
    tblW = tblPr.find(qn('w:tblW'))
    if tblW is None:
        tblW = OxmlElement('w:tblW')
        # tblPr 子元素有 schema 顺序要求，插到 w:jc / w:tblLayout 之前
        tblPr.insert_element_before(
            tblW, 'w:jc', 'w:tblCellSpacing', 'w:tblInd', 'w:tblBorders',
            'w:shd', 'w:tblLayout', 'w:tblCellMar', 'w:tblLook',
            'w:tblCaption', 'w:tblDescription', 'w:tblPrChange',
        )
    tblW.set(qn('w:type'), 'pct')
    tblW.set(qn('w:w'), '5000')

    # 3. 去掉表格缩进
    tblInd = tblPr.find(qn('w:tblInd'))
    if tblInd is not None:
        tblInd.set(qn('w:type'), 'dxa')
        tblInd.set(qn('w:w'), '0')

    # 4. 按原比例把列宽放大到版心宽度
    grid = tbl.find(qn('w:tblGrid'))
    grid_cols = list(grid.findall(qn('w:gridCol'))) if grid is not None else []
    widths = _distribute_column_widths(grid_cols, total_twips)
    if not widths:
        _reorder_tblPr(tblPr)
        return
    for col, w in zip(grid_cols, widths):
        col.set(qn('w:w'), str(w))

    # 5. 同步单元格宽度（合并单元格按跨越列数求和）
    for tr in tbl.findall(qn('w:tr')):
        col_idx = 0
        for tc in tr.findall(qn('w:tc')):
            tcPr = tc.find(qn('w:tcPr'))
            if tcPr is None:
                tcPr = OxmlElement('w:tcPr')
                tc.insert(0, tcPr)

            span = 1
            grid_span = tcPr.find(qn('w:gridSpan'))
            if grid_span is not None:
                try:
                    span = max(1, int(grid_span.get(qn('w:val')) or 1))
                except (TypeError, ValueError):
                    span = 1

            segment = widths[col_idx:col_idx + span]
            cell_twips = sum(segment) if segment else widths[-1]

            tcW = tcPr.find(qn('w:tcW'))
            if tcW is None:
                tcW = OxmlElement('w:tcW')
                # tcPr 内元素有 schema 顺序要求：tcW 紧跟 cnfStyle、排在 gridSpan 之前
                tcPr.insert_element_before(
                    tcW, 'w:gridSpan', 'w:hMerge', 'w:vMerge', 'w:tcBorders',
                    'w:shd', 'w:noWrap', 'w:tcMar', 'w:textDirection',
                    'w:tcFitText', 'w:vAlign', 'w:hideMark', 'w:headers',
                    'w:cellIns', 'w:cellDel', 'w:cellMerge', 'w:tcPrChange',
                )
            tcW.set(qn('w:type'), 'dxa')
            tcW.set(qn('w:w'), str(cell_twips))

            col_idx += span

    # 6. 按 schema 顺序重排 tblPr（set_table_borders 追加边框后可能乱序）
    _reorder_tblPr(tblPr)


def set_header_row_style(row):
    for cell in row.cells:
        for p in cell.paragraphs:
            for run in p.runs:
                run.font.bold = True
        tcPr = cell._element.get_or_add_tcPr()
        shd = OxmlElement('w:shd')
        shd.set(qn('w:fill'), "D9D9D9")
        tcPr.append(shd)


# ============================
# 📌 列表项（项目符号 / 自动编号）缩进
# ============================
# 根因：pandoc 把列表缩进写在 numbering.xml 的 lvl 上
# （bullet：left=720 hanging=360；decimal：left=720 hanging=360），
# 符号后的分隔符是 tab（w:suff 未写 = 默认 tab）。
# 段落自身没有 ind 时显示正常：符号落在 360twips(0.63cm)，
# tab 跳到 720twips(1.27cm) —— 间隙约为一个悬挂区宽度。
# 一旦在段落直接格式里把 ind 写成 left=0/firstLine=0，悬挂缩进被清零，
# 符号后的 tab 不再有对齐目标，只能跳到「默认制表位」
# （pandoc/settings.xml defaultTabStop=720twips≈1.27cm），
# 于是项目符号和正文之间空出一大段 —— 这就是间隙过大的来源。
# 修复：显式给出悬挂缩进，让符号后 tab 重新落在正文起点上。
LIST_LEFT_INDENT_PT = 21.0   # 列表正文起点（≈2 字符，与正文首行缩进视觉对齐）
LIST_HANGING_PT = 13.0       # 符号区宽度（符号起点 → 正文起点），需容下 "•" 与 "10." 这类编号


def _is_numbered_paragraph(para):
    """段落是否带自动编号/项目符号（w:numPr）。"""
    p_pr = para._element.pPr
    return p_pr is not None and p_pr.find(qn('w:numPr')) is not None


def ensure_list_hanging_indent(doc):
    """兜底：带编号的段落必须带悬挂缩进，否则符号后的 tab 会跳到默认制表位。

    正常链路上 beautify 阶段已按列表项统一设置（见 apply_paragraph_style）；
    这里兜住其它入口产出、或后续步骤又把 ind 冲掉的列表段落。
    已有悬挂缩进（first_line_indent 为负）的段落不动，因此可重复调用。
    """
    fixed = 0
    for para in doc.paragraphs:
        if not _is_numbered_paragraph(para):
            continue
        pf = para.paragraph_format
        if pf.first_line_indent is not None and pf.first_line_indent < 0:
            continue
        pf.left_indent = Pt(LIST_LEFT_INDENT_PT)
        pf.first_line_indent = Pt(-LIST_HANGING_PT)
        fixed += 1
    return fixed


def apply_paragraph_style(para, style_cfg, width_cm=5):
    # 如果段落包含图片，则跳过缩进和行距
    has_pic = any(run.element.xpath('.//pic:pic') for run in para.runs)
    if not has_pic:
        # 对齐方式
        alignment_map = {
            "left": WD_PARAGRAPH_ALIGNMENT.LEFT,
            "center": WD_PARAGRAPH_ALIGNMENT.CENTER,
            "right": WD_PARAGRAPH_ALIGNMENT.RIGHT,
            "justify": WD_PARAGRAPH_ALIGNMENT.JUSTIFY
        }
        if "alignment" in style_cfg:
            para.alignment = alignment_map.get(style_cfg["alignment"].lower(), WD_PARAGRAPH_ALIGNMENT.LEFT)
        # 行距
        if "line_spacing" in style_cfg:
            if style_cfg["line_spacing"] / style_cfg['font_size'] == 1.5:
                para.paragraph_format.line_spacing = 1.5
            elif style_cfg["line_spacing"] / style_cfg['font_size'] == 1.25:
                para.paragraph_format.line_spacing = 1.25
            else:
                para.paragraph_format.line_spacing = Pt(style_cfg["line_spacing"])
        # 段前/段后间距
        para.paragraph_format.space_before = Pt(0)
        para.paragraph_format.space_after = Pt(style_cfg.get("space_after", 0))
        if style_cfg.get("left_indent") == 0:
            # 列表项：不做首行缩进，但**必须**保留悬挂缩进。
            # 若把 first_line_indent 也清零（历史写法），编号后的 tab 会跳到
            # 默认制表位，项目符号与正文之间出现大段空白（见上方常量注释）。
            pf = para.paragraph_format
            pf.left_indent = Pt(LIST_LEFT_INDENT_PT)          # 正文起点
            pf.first_line_indent = Pt(-LIST_HANGING_PT)       # 悬挂：符号起点
        else:
            para.paragraph_format.first_line_indent = Pt(style_cfg.get("first_line_indent", 0) * style_cfg['font_size'])

    for run in para.runs:
        if run.element.xpath('.//a:blip'):   # 兼容表格中的图片
            # 设置段落格式：居中对齐，无缩进，单倍行距
            para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
            para.paragraph_format.left_indent = Pt(0)
            para.paragraph_format.right_indent = Pt(0)
            para.paragraph_format.first_line_indent = Pt(0)
            para.paragraph_format.line_spacing = 1.0  # 单倍行距
            # 1. 读取原图尺寸，计算比例缩放后的高度
            extent_node = run._element.xpath('.//wp:extent')[0]
            original_width_emu = int(extent_node.get('cx', 0))
            original_height_emu = int(extent_node.get('cy', 0))

            if width_cm and original_width_emu > 0:
                target_width_emu = Cm(width_cm).emu
                ratio = target_width_emu / original_width_emu
                target_height_emu = int(original_height_emu * ratio)

                # 设置缩放后的宽高
                extent_node.set('cx', str(target_width_emu))
                extent_node.set('cy', str(target_height_emu))
                actual_width = width_cm
                actual_height = round(Emu(target_height_emu).cm, 2)

            # 2. 核心：设置图片为上下环绕型（解决显示不全）
            # 先获取或创建环绕方式节点
            # wrap_nodes = run._element.xpath('.//wp:wrap')
            # if wrap_nodes:
            #     wrap_node = wrap_nodes[0]
            #     # 设置为上下环绕型（TOP_BOTTOM）
            #     wrap_node.set(qn('wp:type'), 'topAndBottom')
            #     # 清除环绕偏移，避免位置异常
            #     wrap_node.set(qn('wp:distanceTop'), '0')
            #     wrap_node.set(qn('wp:distanceBottom'), '0')
            #     wrap_node.set(qn('wp:distanceLeft'), '0')
            #     wrap_node.set(qn('wp:distanceRight'), '0')
        else:
            font = run.font
            if "font_size" in style_cfg:
                font.size = Pt(style_cfg["font_size"])
            if "bold" in style_cfg:
                font.bold = style_cfg["bold"]
            if "italic" in style_cfg:
                font.italic = style_cfg["italic"]
            font.color.rgb = RGBColor(0, 0, 0)
            if "font" in style_cfg:
                run.font.name = style_cfg["font"]
                # 确保rPr存在
                if not hasattr(run._element, 'rPr'):
                    from docx.oxml import OxmlElement
                    run._element.rPr = OxmlElement('w:rPr')
                # 确保rFonts存在
                if run._element.rPr.find(qn('w:rFonts')) is None:
                    from docx.oxml import OxmlElement
                    rFonts = OxmlElement('w:rFonts')
                    run._element.rPr.append(rFonts)
                # 设置中文字体
                run._element.rPr.rFonts.set(qn('w:eastAsia'), style_cfg["font"])


def _get_image_px_size(part):
    """读取图片的原始像素尺寸 (宽, 高)，失败返回 (None, None)。

    优先用 python-docx 内置的图片头解析（无需 PIL），失败再回退 PIL。
    """
    if part is None:
        return None, None
    try:
        image = part.image
        if image.px_width and image.px_height:
            return image.px_width, image.px_height
    except Exception:
        logger.debug("读取图片原始尺寸失败，回退 PIL 解析", exc_info=True)
    try:
        import io
        from PIL import Image as PILImage
        with PILImage.open(io.BytesIO(part.blob)) as im:
            return im.size[0], im.size[1]
    except Exception:
        return None, None


def _is_mermaid_image(doc, embed):
    """判断图片是否为 Mermaid 图表（通过关系目标路径是否包含 mermaid）。

    Mermaid 图由 process_mermaid_charts 生成，路径形如 media/mermaid/{task_id}/xxx.png。
    这类图需要统一固定宽度，避免不同复杂度的图在 Word 中尺寸不一致。
    """
    rel = doc.part.rels.get(embed)
    if rel is None:
        return False
    target = getattr(rel, 'target_ref', '') or ''
    return 'mermaid' in target.lower()


def _compute_mermaid_px_per_cm(doc, median_target_cm):
    """按文档内全部 Mermaid 图的像素宽度中位数，标定本文档的统一缩放比例（px/cm）。

    Mermaid 渲染时所有图使用相同字号（像素值），因此统一 px/cm = 统一图中字号，
    图框大小随内容复杂度自然变化，避免"强制定宽"导致简单图巨大、复杂图过小。
    用中位数标定还能兼容历史不同渲染参数（不同 -s 缩放）产出的图片。
    """
    from statistics import median

    px_widths = []

    def _collect(paras):
        for p in paras:
            for r in p.runs:
                blips = r._element.xpath('.//a:blip')
                if not blips:
                    continue
                embed = blips[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                if not embed or not _is_mermaid_image(doc, embed):
                    continue
                px_w, _ = _get_image_px_size(doc.part.related_parts.get(embed))
                if px_w:
                    px_widths.append(px_w)

    _collect(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                _collect(cell.paragraphs)

    if not px_widths:
        return None
    return median(px_widths) / median_target_cm


def _mermaid_target_size_cm(part, px_per_cm, max_width_cm, max_height_cm, min_width_cm,
                            fallback_aspect=None):
    """按统一 px/cm 计算 Mermaid 图的目标尺寸（cm），并做最大宽/高、最小宽钳制。

    读不到像素尺寸时回退为固定宽度（旧行为），需传入 fallback_aspect（宽/高比）。
    返回 (width_cm, height_cm)。
    """
    px_w, px_h = _get_image_px_size(part)
    if px_w and px_h and px_per_cm:
        width_cm = px_w / px_per_cm
        height_cm = px_h / px_per_cm
        if width_cm > max_width_cm:
            width_cm = max_width_cm
            height_cm = width_cm * px_h / px_w
        elif width_cm < min_width_cm:
            width_cm = min_width_cm
            height_cm = width_cm * px_h / px_w
        if height_cm > max_height_cm:
            height_cm = max_height_cm
            width_cm = height_cm * px_w / px_h
        return width_cm, height_cm
    # 回退：固定宽度，按传入的宽高比换算高度
    aspect = fallback_aspect or 1.6
    width_cm = max_width_cm
    height_cm = width_cm / aspect
    if height_cm > max_height_cm:
        height_cm = max_height_cm
        width_cm = height_cm * aspect
    return width_cm, height_cm


# ============================
# 📝 图名 / 表名（题注）：识别 + 统一居中
# ============================

# 「图1」「图 2-1」「表3」「表 4.1.2」等编号开头
_CAPTION_HEAD_RE = re.compile(r'^\s*(图|表)\s*[0-9０-９]+(?:\s*[-‑—.．·]\s*[0-9０-９]+)*')
# 「图：xxx」「表：xxx」（无编号、中文/英文冒号）标签前缀——生成端统一协议格式
_CAPTION_LABEL_RE = re.compile(r'^\s*(图|表)\s*[:：]\s*\S+')
# 剥离「图：/表：」标签前缀（名称部分）
_CAPTION_LABEL_PREFIX_RE = re.compile(r'^\s*(图|表)\s*[:：]')
# 题注里不该出现的句中标点——出现即视为正文段落，不当作图名/表名
# （冒号不算：编号式的"表1：xxx"很常见，但它只在无编号时才用于排除引导语）
_CAPTION_INLINE_PUNCT = ('，', '。', '；', '！', '？', ',', ';', '!', '?')
# 无编号前缀时，超过此长度不再视为题注
_CAPTION_MAX_CHARS = 35
# 表格/图片前的引导语（"设备清单如下表所示："），不是表名
_CAPTION_GUIDE_RE = re.compile(
    r'(如下表所示|如下所示|见下表|见下图|详见下表|如下表|如下|下表|所示)[：:。.、]?\s*$'
)


def _caption_like(text):
    """判断段落文本是否像图名/表名。

    - 以「图N / 表N」编号开头且不含句中标点 → 是题注（不论长短，例如
      「表1：110kV三相双绕组油浸自冷式有载调压变压器（SZ□-25000/110）组部件清单」）
    - 以「图：/表：」标签前缀开头（无编号，生成端统一协议格式）且不含句中标点 → 是题注（不论长短）
    - 无编号：长度 <= 35、不含句中标点与冒号、且不是「…如下表所示：」这类引导语 → 视为题注
    """
    t = (text or '').strip()
    if not t:
        return False
    if any(ch in t for ch in _CAPTION_INLINE_PUNCT):
        return False
    if _CAPTION_HEAD_RE.match(t):
        return True
    # 「图：/表：」标签前缀（无编号，生成端统一协议）：名称非空、不含句中标点，不限长度；
    # 仍排除「…如下表所示」类引导语
    if _CAPTION_LABEL_RE.match(t) and not _CAPTION_GUIDE_RE.search(t):
        return True
    if len(t) > _CAPTION_MAX_CHARS:
        return False
    if '：' in t or ':' in t:  # 无编号却带冒号 → 多半是引导语
        return False
    return not _CAPTION_GUIDE_RE.search(t)


def _caption_name(text):
    """取图名/表名的名称部分：去掉原有的「图N/表N」编号前缀与「图：/表：」标签前缀。

    原正文里常常自带编号（"表1：xxx"）或标签前缀（"图：xxx"），统一由程序重排编号，
    避免出现"表1 表1 xxx"。
    """
    t = (text or '').strip()
    t = _CAPTION_HEAD_RE.sub('', t)
    t = _CAPTION_LABEL_PREFIX_RE.sub('', t)
    t = t.lstrip('：:、,，.。-—·')
    return t.strip()


def _style_caption_para(para):
    """题注段落统一格式：居中、无缩进、黑体小五、1.25 倍行距。"""
    para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    pf = para.paragraph_format
    pf.first_line_indent = Pt(0)
    pf.left_indent = Pt(0)
    pf.right_indent = Pt(0)
    pf.line_spacing = Pt(10.5 * 1.3 * 1.25)
    for run in para.runs:
        run.font.name = '黑体'
        run.font.size = Pt(10.5)
        run.font.color.rgb = RGBColor(0, 0, 0)
        rPr = run._element.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = OxmlElement('w:rFonts')
            rPr.append(rFonts)
        for attr in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
            rFonts.set(qn(attr), '黑体')


def _replace_para_text(para, text):
    """整段重写文本（保留段落属性），用于把图名重排为「图N 名称」。"""
    if not para.runs:
        para.add_run(text)
        return
    para.runs[0].text = text
    for run in para.runs[1:]:
        run.text = ''


def _move_caption_after_image(para):
    """图名写在图片上方时，把题注段移到其下方最近的图片段落之后（图题规范在图下）。

    仅当图名段之后能找到含图片的段落（中间可隔空段落）才移动；遇到正文段落则保持原位，
    避免误动文档结构。
    """
    el = para._element
    parent = el.getparent()
    if parent is None:
        return
    next_el = el.getnext()
    while next_el is not None:
        if not next_el.tag.endswith('p'):
            break
        if next_el.xpath('.//a:blip'):
            parent.remove(el)
            next_el.addnext(el)
            return
        if (next_el.text or '').strip():
            break
        next_el = next_el.getnext()


def ensure_captions_centered(doc, start_caption_count=0):
    """兜底：把正文（顶层段落）里漏网的图名/表名统一转为居中题注。

    正常链路上题注已在表格/图片处理阶段生成并居中，这里兜住两类漏网：
    - 名称过长或与图/表之间隔了空段落、图名写在图片上方，当时未被识别为题注；
    - 沿用正文样式（Body Text / 正文）因而左对齐的图名/表名。

    图名统一重排编号（接在 center_and_resize_images 累计图数之后）并移到图片下方；
    表名由 apply_table_captions 负责编号，漏网表名仅转样式不重排。

    返回被规整的段落数。
    """
    try:
        caption_style = doc.styles['Caption']
    except KeyError:
        caption_style = None

    fixed = 0
    caption_count = start_caption_count
    for para in doc.paragraphs:
        if para._element.xpath('.//a:blip'):
            continue  # 图片所在段落本身不动
        if para.style.name.lower() == 'caption':
            _style_caption_para(para)  # 已是题注：确保居中 + 无缩进
            continue
        text = para.text.strip()
        if not text or not _caption_like(text):
            continue
        if re.match(r'^\s*图', text):
            # 图名：重排编号（去旧编号/标签前缀）→ 移到图片下方 → 转题注样式
            caption_count += 1
            _replace_para_text(para, f"图{caption_count} {_caption_name(text)}")
            _move_caption_after_image(para)
            if caption_style is not None:
                para.style = caption_style
            _style_caption_para(para)
            fixed += 1
        elif re.match(r'^\s*表', text):
            # 漏网表名：仅转样式、不重排编号（表号由 apply_table_captions 统一管理）
            if caption_style is not None:
                para.style = caption_style
            _style_caption_para(para)
            fixed += 1
    return fixed


def center_and_resize_images(doc, max_width_cm=15.0, max_height_cm=15.0, min_width_cm=7.0,
                              mermaid_width_cm=13.0, mermaid_median_width_cm=11.0,
                              mermaid_min_width_cm=4.0):
    """
    📷 图片自动居中 + 限制最大宽度/高度（等比例缩放）
    使用直接修改XML extent节点的方式，性能更好

    排版规范 1.3：较大图片单张控制15厘米（与左右边距对齐：A4 21cm - 左3cm - 右3cm），
    较小图片两张左右排列时单张控制7厘米（min_width_cm=7.0）。

    Mermaid 图表特殊处理：按全文统一的"像素/厘米"比例缩放
    （以文档内 Mermaid 图像素宽度中位数 ≈ mermaid_median_width_cm 标定），
    保证不同复杂度的图在 Word 中字号/节点大小一致，不再一会大一会小；
    仅在超出 mermaid_width_cm 最大宽度 / max_height_cm 最大高度时做钳制。
    """
    mermaid_px_per_cm = _compute_mermaid_px_per_cm(doc, mermaid_median_width_cm)

    img_count = 0  # 图片计数器，用于生成递增编号
    for para in doc.paragraphs:
        for run in para.runs:
            # 查找图片元素
            drawing = run._element.xpath('.//a:blip')
            if not drawing:
                continue
            embed = drawing[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
            if not embed:
                continue

            # 获取 part
            part = doc.part.related_parts.get(embed)
            if not part:
                continue
            img_count += 1

            # 判断是否为 Mermaid 图表（需要定宽处理）
            is_mermaid = _is_mermaid_image(doc, embed)

            # 找图片之后最近的「非空段落」作为候选图名：
            # 空段落要继续往后找（否则会生成只有一个"图N"的空题注，真正的图名原地不动、不居中）；
            # 遇到表格/又一张图等非段落块则停止，避免抓到无关正文。
            next_para = None
            next_para_text = ""
            try:
                from docx.text.paragraph import Paragraph
                next_element = para._element.getnext()
                while next_element is not None:
                    if not next_element.tag.endswith('p'):
                        break
                    candidate = Paragraph(next_element, para._parent)
                    text = candidate.text.strip()
                    if not text:
                        next_element = next_element.getnext()
                        continue
                    if candidate._element.xpath('.//a:blip'):
                        break
                    next_para = candidate
                    next_para_text = text
                    break
            except Exception as e:
                print(f"获取下一段落时出错: {e}")

            # 只有候选段落确实像图名时才转成题注；否则保留原文（不误删正文、不生成长短不一的空题注）
            if next_para is not None and _caption_like(next_para_text):
                caption_text = f"图{img_count} {_caption_name(next_para_text)}".rstrip()
                parent = para._element.getparent()
                caption_para = doc.add_paragraph()
                if parent is not None:
                    parent.insert(parent.index(para._element) + 1, caption_para._element)
                    caption_para.add_run(caption_text)
                    try:
                        caption_para.style = "Caption"
                    except KeyError:
                        logger.debug("文档未定义 Caption 样式，使用默认样式")
                    _style_caption_para(caption_para)
                    next_para.clear()  # 原图名已并入题注，清空避免重复

            # 直接修改XML extent节点调整图片尺寸
            try:
                extent_nodes = run._element.xpath('.//wp:extent')
                if not extent_nodes:
                    print(f"⚠️ 未找到图片extent节点")
                    para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                    continue

                extent_node = extent_nodes[0]
                original_width_emu = int(extent_node.get('cx', 0))
                original_height_emu = int(extent_node.get('cy', 0))

                if original_width_emu == 0 or original_height_emu == 0:
                    print(f"⚠️ 图片尺寸无效")
                    para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                    continue

                # 转换为厘米
                original_width_cm = Emu(original_width_emu).cm
                original_height_cm = Emu(original_height_emu).cm


                # 先算出原始图片宽/高度比例
                aspect_ratio = original_width_cm / original_height_cm

                if is_mermaid:
                    # Mermaid 图表：按统一 px/cm 缩放（全文字号一致），再钳制最大宽/高
                    original_width_cm, original_height_cm = _mermaid_target_size_cm(
                        part, mermaid_px_per_cm,
                        max_width_cm=mermaid_width_cm,
                        max_height_cm=max_height_cm,
                        min_width_cm=mermaid_min_width_cm,
                        fallback_aspect=aspect_ratio,
                    )
                else:
                    if original_width_cm > max_width_cm:
                        original_width_cm = max_width_cm
                        original_height_cm = original_width_cm / aspect_ratio
                    elif original_width_cm < min_width_cm:
                        original_width_cm = min_width_cm
                        original_height_cm = original_width_cm / aspect_ratio
                    if original_height_cm > max_height_cm:
                        original_height_cm = max_height_cm
                        original_width_cm = original_height_cm * aspect_ratio
                # 将厘米转换为 EMU 单位（1厘米 = 360000 EMU）
                new_width_emu = int(Cm(original_width_cm).emu)
                new_height_emu = int(Cm(original_height_cm).emu)
                # 设置缩放后的宽高（必须使用 EMU 单位）
                extent_node.set('cx', str(new_width_emu))
                extent_node.set('cy', str(new_height_emu))

                # 设置段落格式：居中对齐，无缩进，单倍行距
                para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                para.paragraph_format.left_indent = Pt(0)
                para.paragraph_format.right_indent = Pt(0)
                para.paragraph_format.first_line_indent = Pt(0)
                para.paragraph_format.line_spacing = 1.0

            except Exception as e:
                print(f"⚠️ 处理图片时出错: {e}")
                para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                continue

    # 表格单元格内的图片：主循环只遍历顶层段落，这里单独处理表格内的 Mermaid 图，
    # 与正文使用同一个 mermaid_px_per_cm 比例，保证全文字号一致。
    # 注意：本函数必须在 apply_paragraph_style 处理表格样式之后调用，
    # 否则表格内图片会被其默认 width_cm=5 覆盖。
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    for run in para.runs:
                        drawing = run._element.xpath('.//a:blip')
                        if not drawing:
                            continue
                        embed = drawing[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed')
                        if not embed or not _is_mermaid_image(doc, embed):
                            continue
                        extent_nodes = run._element.xpath('.//wp:extent')
                        if not extent_nodes:
                            continue
                        extent_node = extent_nodes[0]
                        original_width_emu = int(extent_node.get('cx', 0))
                        original_height_emu = int(extent_node.get('cy', 0))
                        if original_width_emu == 0 or original_height_emu == 0:
                            continue
                        aspect_ratio = Emu(original_width_emu).cm / Emu(original_height_emu).cm
                        new_width_cm, new_height_cm = _mermaid_target_size_cm(
                            doc.part.related_parts.get(embed), mermaid_px_per_cm,
                            max_width_cm=mermaid_width_cm,
                            max_height_cm=max_height_cm,
                            min_width_cm=mermaid_min_width_cm,
                            fallback_aspect=aspect_ratio,
                        )
                        extent_node.set('cx', str(int(Cm(new_width_cm).emu)))
                        extent_node.set('cy', str(int(Cm(new_height_cm).emu)))
                        para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER

    return img_count


def apply_table_captions(doc, start_count=0):
    """把表格上方的「表名」段落转成居中的题注（Caption 样式）。

    - 从表格上方**最近的非空段落**取名（跳过空段落）：原逻辑只看紧邻元素，
      中间夹了空段落时会生成一个只有"表N"的空题注，真正的表名留在原地不居中；
    - 只有确实像表名时才转题注，"设备清单如下表所示："这类引导语保持原样；
    - 名称里已有的"表N"前缀会被去掉，编号按表格顺序统一重排。

    返回累计的表格题注计数。
    """
    table_count = start_count
    for table in doc.tables:
        table_para = table._element.getprevious()
        while table_para is not None:
            if table_para.tag.endswith('p'):
                if (table_para.text or '').strip():
                    break
                table_para = table_para.getprevious()  # 空段落 → 继续往前找
            else:
                table_para = None  # 表格等其它块级元素 → 视为上方没有表名
                break

        candidate = (table_para.text or '').strip() if table_para is not None else ''
        if table_para is None or not _caption_like(candidate):
            continue

        table_count += 1
        caption_text = f"表{table_count} {_caption_name(candidate)}".rstrip()
        caption_para = doc.add_paragraph(caption_text)
        try:
            caption_para.style = "Caption"
        except KeyError:
            logger.debug("文档未定义 Caption 样式，使用默认样式")
        _style_caption_para(caption_para)  # 居中 + 无缩进 + 黑体小五 + 1.25 倍行距

        # 题注插到表格上方，删除原标题段落
        table_para.addnext(caption_para._element)
        table_para.getparent().remove(table_para)
    return table_count


def beautify_docx_with_config(tech_doc, output_path, cfg, task_bid):
    # 获取配置
    for para in tech_doc.paragraphs:
        style_name = para.style.name.lower()
        for i in range(1, 6):
            if f"heading {i}" in style_name:
                para.text = para.text.replace('\t', '')
                apply_paragraph_style(para, cfg.get(f"heading_{i}", {}))
                if i == 1:
                    # 排版规范：一级标题之前插入分页符。
                    # 用 pageBreakBefore 属性实现——标题本就在页首时不会产生空白页
                    para.paragraph_format.page_break_before = True
                break
        else:
            # 目录块（"目  录"标题段与目录域段）已在 modify_toc_style 中按规范 1.2.3
            # 设置好格式（标题宋体小四加粗居中、域段1.15倍行距），此处跳过避免被正文样式覆盖
            if para.text.strip() == '目  录' or para._element.xpath('.//w:fldChar'):
                continue
            # pandoc 会把标题后首段标成 "First Paragraph" 样式（无首行缩进），统一改回
            # 正文样式。该处理合并进本次已有的遍历完成，避免整包打开+保存两次
            try:
                if para.style and para.style.name == "First Paragraph":
                    para.style = "Body Text"
            except (KeyError, ValueError):
                logger.debug("文档未定义 Body Text 样式，First Paragraph 保持原样式")
            # 获取段落的numPr节点（编号配置节点）
            p_pr = para._element.pPr
            num_pr = p_pr.find(qn('w:numPr')) if p_pr is not None else None  # 获取是否含有编号配置
            # 深拷贝整个paragraph配置字典，确保修改不会影响原始配置
            paragraph = copy.deepcopy(cfg.get("paragraph", {}))
            # 对于简单类型，直接赋值即可，不需要copy.copy()
            if num_pr is not None:
                paragraph['left_indent'] = 0
                paragraph['first_line_indent'] = 0
            apply_paragraph_style(para, paragraph)
    # 兜底：带编号的段落必须带悬挂缩进，否则编号后的 tab 会跳到默认制表位，
    # 项目符号与正文之间出现大段空白
    ensure_list_hanging_indent(tech_doc)
    # -------------------------

    table_style = cfg.get("table_text", {})
    # 确保table_style包含必要的font_size键
    if 'font_size' not in table_style:
        table_style['font_size'] = 12  # 默认字体大小
    # 表名 → 居中题注（先做，题注段落随后不会再被正文样式循环覆盖）
    apply_table_captions(tech_doc)
    # 表格宽度统一撑满版心（pandoc 默认网格宽 13.97cm，比版心窄且按内容自适应）
    usable_width_cm = _usable_width_cm(tech_doc)
    for table in tech_doc.tables:
        set_table_borders(table)
        # 表格宽度统一撑满版心（顶到页面左右两端）
        set_table_full_width(table, usable_width_cm)
        # 排版规范 1.4：表格整体居中
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        set_header_row_style(table.rows[0])  # 设置表头样式
        for row in table.rows:
            for cell in row.cells:
                cell.vertical_alignment = 1
                for p in cell.paragraphs:
                    apply_paragraph_style(p, table_style)
    # -------------------------
    # 图片居中 + 缩放（必须在表格样式循环之后：apply_paragraph_style 默认把表格内图片
    # 压到 width_cm=5，若先缩放图片再套表格样式，表格内 Mermaid 图的尺寸会被覆盖回 5cm）
    # 图片居中 + 缩放（必须在表格样式循环之后：apply_paragraph_style 默认把表格内图片
    # 压到 width_cm=5，若先缩放图片再套表格样式，表格内 Mermaid 图的尺寸会被覆盖回 5cm）
    # 返回累计图数，供 ensure_captions_centered 兜底时接续重排图号
    img_count = center_and_resize_images(tech_doc)
    # 兜底：正文里漏网（过长名称、与图/表之间隔了空段落、图名在图上方）或
    # 沿用正文样式的图名、表名，统一转为居中题注；图号接续 img_count 重排
    ensure_captions_centered(tech_doc, start_caption_count=img_count)
    # 页脚页码（-X- 宋体小五居中、底端1.7cm；直接写入最终文档，不依赖 pandoc 参考文档行为）
    from zhibiao.Util.word_template import add_page_number_footer
    add_page_number_footer(tech_doc)
    # 添加封面
    tech_doc = generate_cover(tech_doc, task_bid)
    # 封面生成函数会把节边距重置为写死的英寸值，需按配置重新应用页面设置
    # （排版规范 1.1.4：上3.2 下2.5 左3 右3 cm）
    from zhibiao.Util.word_template import set_page_settings
    set_page_settings(tech_doc, cfg.get("page", {}))
    tech_doc.save(output_path)


# ============================
# 🚀 Markdown 转 DOCX
# ============================

def _sanitize_markdown_images(markdown_text, base_dir=None):
    """将指向不存在文件的图片引用替换为占位文本，避免 Pandoc 报错中断转换。"""
    def _replace(match):
        alt_text = match.group(1) or ""
        img_path = match.group(2)
        # 保留网络图片和 data URI
        if img_path.startswith(("http://", "https://", "data:")):
            return match.group(0)
        # 解析路径
        full_path = img_path
        if base_dir and not os.path.isabs(img_path):
            full_path = os.path.join(base_dir, img_path)
        if os.path.exists(full_path):
            return match.group(0)
        label = alt_text or os.path.basename(img_path) or "图片"
        return f"【材料缺失：{label}】"

    return re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _replace, markdown_text)


_PANDOC_LUA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pandoc")
_LATEX_REPLACEMENTS_LUA = os.path.join(_PANDOC_LUA_DIR, "latex_replacements.lua")
_PANDOC_REQUEST_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _html_to_docx_bytes(html_text, reference_docx, cwd=None):
    """用一次 Pandoc 调用把 HTML 转成 DOCX 字节流（不落中间文件）。

    Args:
        html_text: HTML 文本。
        reference_docx: Pandoc ``--reference-doc`` 样式模板路径。
        cwd: Pandoc 进程工作目录（图片、Filter 临时文件相对此目录解析）。

    Raises:
        RuntimeError: Pandoc 返回非零退出码时。
    """
    cmd = [
        "pandoc",
        "-f", "html+tex_math_dollars+raw_tex+tex_math_double_backslash+tex_math_single_backslash",
        "-t", "docx",
        "-o", "-",
        "--highlight-style", "tango",
        "--lua-filter", _LATEX_REPLACEMENTS_LUA,
        "--reference-doc", reference_docx,
        "--request-header", f"User-Agent: {_PANDOC_REQUEST_UA}",
    ]
    result = subprocess.run(
        cmd,
        input=html_text.encode("utf-8"),
        capture_output=True,
        text=False,
        shell=False,
        cwd=cwd,
    )
    if result.returncode != 0:
        err = (result.stderr or b"").decode("utf-8", "ignore").strip()
        logger.error("Pandoc HTML→DOCX 转换失败: %s", err[:4000])
        raise RuntimeError(err or "Pandoc HTML→DOCX conversion failed")
    if result.stderr:
        logger.warning(
            "Pandoc warning (HTML→DOCX): %s",
            result.stderr.decode("utf-8", "ignore").strip()[:4000],
        )
    return result.stdout


def html_to_docx_single_pass(html_content, task_bid, output_path=None, config=None):
    """
    HTML → DOCX 单次转换（新链路，替代旧的 markdown 中间步）。

    流程：HTML（ProseMirror JSON 生成） → 单次 Pandoc HTML→DOCX
          → beautify_docx_with_config（样式美化）
    """
    if not output_path:
        output_path = os.path.join(MEDIA_ROOT, 'export_bid', f'投标文件_{int(datetime.datetime.now().timestamp())}.docx')

    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # 清理 HTML 中指向不存在文件的图片（避免 pandoc 报错）
    html_content = _sanitize_html_images(html_content, base_dir=MEDIA_ROOT)
    # 未替换的图库占位符 → 可见提示文本，避免空白段
    html_content = _convert_placeholders(html_content)

    # HTML → DOCX（单次 Pandoc 调用）
    from zhibiao.Util.word_template import gen_example

    reference_name = gen_example(config)
    reference_path = os.path.abspath(reference_name)

    import time as _time
    _t0 = _time.perf_counter()
    try:
        docx_bytes = _html_to_docx_bytes(
            html_content,
            reference_docx=reference_path,
            cwd=os.path.dirname(os.path.abspath(output_path)),
        )
        logger.info("导出 pandoc 转换耗时 %.1fs, HTML %.1fMB", _time.perf_counter() - _t0,
                    len(html_content) / 1e6)
        with open(output_path, "wb") as f:
            f.write(docx_bytes)
        if not os.path.exists(output_path):
            raise FileNotFoundError(f"导出失败，未生成文件: {output_path}")
    finally:
        if os.path.exists(reference_path):
            os.remove(reference_path)

    # 样式美化
    _t1 = _time.perf_counter()
    doc = modify_toc_style(output_path)
    beautify_docx_with_config(doc, output_path, config, task_bid)
    logger.info("导出样式美化耗时 %.1fs, 输出 %.1fMB", _time.perf_counter() - _t1,
                os.path.getsize(output_path) / 1e6)
    return "🎨 样式配置完成！"


def _sanitize_html_images(html_text, base_dir=None):
    """HTML 图片本地化 + 缺失占位，供 Pandoc 正常嵌入。

    - 本地媒体路径（如 /media/mermaid/xxx.png，MEDIA_ROOT 下确实存在的文件）
      重写 src 为**绝对文件路径**——Pandoc 只认本地绝对路径/URL，'/media/...' 会被静默丢弃（mermaid 导出缺失的根因）；
    - http(s)/data URI 原样保留；
    - 指向不存在文件的图片替换为占位文本，避免 Pandoc 报错。
    """
    from django.conf import settings

    media_url = (getattr(settings, "MEDIA_URL", "/media/") or "/").rstrip("/") + "/"

    def _local_abs(src: str) -> str | None:
        """把本地媒体 URL/相对路径映射为存在的绝对路径；找不到返回 None。"""
        candidates = []
        if src.startswith(media_url):
            candidates.append(os.path.join(base_dir, src[len(media_url):]))
        if os.path.isabs(src):
            candidates.append(src)
        else:
            candidates.append(os.path.join(base_dir, src.lstrip("/")))
        for c in candidates:
            if os.path.exists(c):
                return os.path.abspath(c).replace("\\", "/")
        return None

    def _replace(match):
        img_tag = match.group(0)
        src_match = re.search(r'src=["\']([^"\']+)["\']', img_tag)
        if not src_match:
            return img_tag
        img_path = src_match.group(1)
        # 保留网络图片和 data URI
        if img_path.startswith(("http://", "https://", "data:")):
            return img_tag
        local = _local_abs(img_path) if base_dir else None
        if local:
            # 重写为 pandoc 可嵌入的绝对路径
            return re.sub(r'src=["\'][^"\']*["\']', f'src="{local}"', img_tag, count=1)
        # 文件不存在：替换为占位段落
        alt_match = re.search(r'alt=["\']([^"\']*)["\']', img_tag)
        label = alt_match.group(1) if alt_match else "图片"
        return f"<p>【材料缺失：{label}】</p>"

    return re.sub(r'<img[^>]+>', _replace, html_text)


# 图库占位符：<p data-placeholder="[图：xxx]"></p>（技术标生成端协议）
_PLACEHOLDER_P_RE = re.compile(
    r'<p[^>]*\bdata-placeholder=["\']\[(图|表|图片)：([^"\']*)\]["\'][^>]*>\s*</p>',
    re.IGNORECASE,
)

# 文本变体（历史脏数据）：<p>[图：xxx]</p> —— 流式链路模型输出的 markdown
# 占位符经 pandoc 转换后的形态，写入链现已归一为 data-placeholder 协议，
# 这里兜底归一之前落库的旧正文。
_PLACEHOLDER_TEXT_P_RE = re.compile(
    r'<p>\s*\[(?:图|表|图片)：([^<]{0,120})\]\s*</p>',
)


def _convert_placeholders(html_text):
    """把未替换的「图库图片占位符」段落转成可见提示文本，避免导出空白段。

    技术标生成端协议：<p data-placeholder="[图：污水处理厂现场照片]"></p>
    用户未在编辑页插入真实图片时，导出为「【待插入图片：xxx】」，让 Word 里
    能看到缺失位置而不是静默空白。
    """
    def _repl(m):
        label = (m.group(2) or '').strip() or (m.group(1) or '').strip() or '图片'
        return f'<p>【待插入图片：{label}】</p>'

    def _text_repl(m):
        label = (m.group(1) or '').strip() or '图片'
        return f'<p>【待插入图片：{label}】</p>'

    html_text = _PLACEHOLDER_P_RE.sub(_repl, html_text or '')
    return _PLACEHOLDER_TEXT_P_RE.sub(_text_repl, html_text)


def modify_toc_style(docx_path):
    """插入三级目录域并设置目录样式（排版规范 1.2.3）。

    pandoc 会忽略参考文档的正文内容，因此参考文档里的目录域不会进入导出文件，
    必须在转换后直接往最终文档开头插入目录。

    - 目录标题"目  录"：宋体、小四、加粗、居中、1.5倍行距、段前段后0、两字间空两格
    - 目录域 TOC \\o "1-3"（统一自动生成至三级目录），dirty 标记使 Word 打开时提示更新
    - 目录条目样式 TOC 1-3：宋体、小四、段前段后0、1.15倍行距
    """
    from docx.enum.style import WD_STYLE_TYPE
    doc = Document(docx_path)

    def _set_style_font(style, font="宋体", size=12, bold=False):
        style.font.name = font
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = RGBColor(0, 0, 0)
        rPr = style._element.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = OxmlElement('w:rFonts')
            rPr.append(rFonts)
        rFonts.set(qn('w:ascii'), font)
        rFonts.set(qn('w:hAnsi'), font)
        rFonts.set(qn('w:eastAsia'), font)
        rFonts.set(qn('w:cs'), font)

    # 目录条目样式：宋体小四、段前段后0、1.15倍行距
    for lvl in (1, 2, 3):
        name = f"TOC {lvl}"
        try:
            toc_entry_style = doc.styles[name]
        except KeyError:
            try:
                toc_entry_style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH, builtin=True)
            except Exception:
                continue
        _set_style_font(toc_entry_style, size=12, bold=False)
        pf = toc_entry_style.paragraph_format
        pf.line_spacing = 1.15
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)

    # "目录"标题样式（若文档已定义 TOC Heading 样式则一并规整）
    try:
        toc_heading_style = doc.styles["TOC Heading"]
        _set_style_font(toc_heading_style, size=12, bold=True)
        toc_heading_style.paragraph_format.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
    except (KeyError, AttributeError):
        logger.debug("文档未定义 TOC Heading 样式，跳过规整")

    # 文档中尚无目录域时，在正文开头插入"目  录"标题 + 目录域
    if 'TOC \\o' not in doc._body._element.xml:
        body = doc._body._element

        # 目录域段落（后插，位于标题段之下）
        toc_para = doc.add_paragraph()
        toc_para.paragraph_format.line_spacing = 1.15
        toc_para.paragraph_format.space_before = Pt(0)
        toc_para.paragraph_format.space_after = Pt(0)
        toc_run = toc_para.add_run()
        fld_begin = OxmlElement('w:fldChar')
        fld_begin.set(qn('w:fldCharType'), 'begin')
        fld_begin.set(qn('w:dirty'), 'true')  # Word 打开时自动更新目录
        instr = OxmlElement('w:instrText')
        instr.set(qn('xml:space'), 'preserve')
        instr.text = r'TOC \o "1-3" \h \z \u'
        fld_sep = OxmlElement('w:fldChar')
        fld_sep.set(qn('w:fldCharType'), 'separate')
        placeholder = OxmlElement('w:t')
        placeholder.text = '（打开文档后按 Ctrl+A 再按 F9，或右键"更新域"生成目录）'
        fld_end = OxmlElement('w:fldChar')
        fld_end.set(qn('w:fldCharType'), 'end')
        for el in (fld_begin, instr, fld_sep, placeholder, fld_end):
            toc_run._r.append(el)

        # 目录标题段落："目  录"（两个字之间空两格），宋体小四加粗居中
        title_para = doc.add_paragraph()
        title_para.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
        title_pf = title_para.paragraph_format
        title_pf.line_spacing = 1.5
        title_pf.space_before = Pt(0)
        title_pf.space_after = Pt(0)
        title_run = title_para.add_run('目  录')
        title_run.font.name = '宋体'
        title_run.font.size = Pt(12)
        title_run.font.bold = True
        title_run.font.color.rgb = RGBColor(0, 0, 0)
        rPr = title_run._element.get_or_add_rPr()
        rFonts = rPr.find(qn('w:rFonts'))
        if rFonts is None:
            rFonts = OxmlElement('w:rFonts')
            rPr.append(rFonts)
        rFonts.set(qn('w:eastAsia'), '宋体')
        rFonts.set(qn('w:ascii'), '宋体')
        rFonts.set(qn('w:hAnsi'), '宋体')

        # 移到正文最前（封面在后续 generate_cover 中插入，会排在目录之前）
        body.insert(0, toc_para._element)
        body.insert(0, title_para._element)
    return doc


# 生成封面
def generate_cover(doc, task_bid):
    bid_cover = task_bid.bid_cover
    if bid_cover == 1:
        from zhibiao.cover.cover1 import cover1
        doc = cover1(doc, task_bid.bid_name)
    elif bid_cover == 2:
        from zhibiao.cover.cover2 import cover2
        doc = cover2(doc, task_bid.bid_name)
    else:
        from zhibiao.cover.cover3 import cover3
        doc = cover3(doc, task_bid.bid_name)
    return doc
