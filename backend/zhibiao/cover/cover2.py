from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import datetime


def cover2(doc, title):
    # 2. 设置封面页面样式（A4纸、纵向、边距）
    section = doc.sections[0]
    section.page_width = Inches(8.27)
    section.page_height = Inches(11.69)
    section.left_margin = Inches(1.5)
    section.right_margin = Inches(1.5)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)

    # 段落对齐方式映射表
    ALIGNMENT_MAP = {
        0: 'left',  # WD_ALIGN_PARAGRAPH.LEFT
        1: 'center',  # WD_ALIGN_PARAGRAPH.CENTER
        2: 'right',  # WD_ALIGN_PARAGRAPH.RIGHT
        3: 'justify',  # WD_ALIGN_PARAGRAPH.JUSTIFY
        4: 'distribute'  # WD_ALIGN_PARAGRAPH.DISTRIBUTE
    }

    # 辅助函数：设置字体样式
    def set_font_style(run, font_name, size, bold=False, color=RGBColor(0, 0, 0)):
        run.font.name = font_name
        # 确保中文字体生效
        rPr = run.element.rPr
        if rPr is None:
            rPr = OxmlElement('w:rPr')
            run.element.append(rPr)
        rFonts = OxmlElement('w:rFonts')
        rFonts.set(qn('w:eastAsia'), font_name)
        rPr.append(rFonts)

        run.font.size = size
        run.font.bold = bold
        run.font.color.rgb = color

    # ========== 核心修改：直接操作XML插入函数 ==========
    def create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.LEFT, space_after=Pt(0), line_spacing=1.0):
        """创建一个新段落，并插入到文档 body 的最开头（所有元素之前）"""
        # 1. 创建底层 XML 元素
        p = OxmlElement('w:p')

        # 2. 设置段落格式 (对齐方式、段后距)
        pPr = OxmlElement('w:pPr')
        p.append(pPr)

        # 设置对齐方式 - 处理枚举值转换为字符串
        jc = OxmlElement('w:jc')
        # 如果是枚举对象，获取其值；否则直接使用
        if hasattr(align, 'value'):
            align_value = ALIGNMENT_MAP.get(align.value, 'left')
        elif isinstance(align, int):
            align_value = ALIGNMENT_MAP.get(align, 'left')
        else:
            align_value = align
        jc.set(qn('w:val'), align_value)
        pPr.append(jc)

        # 设置段后间距
        spacing = OxmlElement('w:spacing')
        spacing.set(qn('w:after'), str(int(space_after.pt * 20)))  # 单位是二十分之一点
        # 设置行距
        spacing.set(qn('w:line'), str(int(line_spacing * 240)))  # 单位是二百四十分之一行
        spacing.set(qn('w:lineRule'), 'auto')  # 自动行距
        pPr.append(spacing)

        # 3. 插入到 body 的第一个位置 (索引0)
        # 这会将新段落放在目录域、表格或任何现有内容之前
        body = doc._body._element
        body.insert(0, p)

        # 4. 将 XML 元素包装为 Python 对象以便后续操作 (add_run)
        from docx.text.paragraph import Paragraph
        return Paragraph(p, doc)

    # ========== 开始插入封面内容 ==========

    # 封面末尾添加分页符（实际上是插入在所有封面的最下方，即原有内容上方）
    pb_para = create_and_insert_paragraph()
    pb_para.add_run().add_break(WD_BREAK.PAGE)

    # 8. 日期
    date_para = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.CENTER, space_after=Pt(0))
    current_date = datetime.datetime.now().strftime("%Y年%m月%d日")
    date_run = date_para.add_run(f"投标日期：{current_date}")
    set_font_style(date_run, "仿宋", Pt(15.5), bold=True)

    # 日期前的空行 (循环3次)
    for i in range(3):
        create_and_insert_paragraph(space_after=Pt(12))

    # 7. 项目编号
    info_para2 = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.CENTER, space_after=Pt(0))
    info_run2 = info_para2.add_run("项目编号：\t____________________")
    set_font_style(info_run2, "仿宋", Pt(16), bold=True)

    # 6. 投标人名称
    info_para1 = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.CENTER, space_after=Pt(24))
    info_run1 = info_para1.add_run("投标人名称：\t____________________")
    set_font_style(info_run1, "仿宋", Pt(16), bold=True)

    # 副标题和作者信息之间的空行 (循环6次)
    for i in range(6):
        create_and_insert_paragraph(space_after=Pt(12))

    # 5. 副标题
    sub_title_para = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.CENTER, space_after=Pt(0), line_spacing=1.5)
    sub_title_run = sub_title_para.add_run("资格性投标文件")
    set_font_style(sub_title_run, "仿宋", Pt(26), bold=True)

    # 4. 封面标题
    title_para = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.CENTER, space_after=Pt(0), line_spacing=1.5)
    title_run = title_para.add_run(title)
    set_font_style(title_run, "仿宋", Pt(26), bold=True)

    # 封面标题前的空行 (循环3次)
    for i in range(3):
        create_and_insert_paragraph(space_after=Pt(12))

    # 3. 右上角"（正本）"
    project_number_para = create_and_insert_paragraph(align=WD_ALIGN_PARAGRAPH.RIGHT, space_after=Pt(48))
    project_number_run = project_number_para.add_run("（正本）")
    set_font_style(project_number_run, "仿宋", Pt(18), bold=True)

    return doc

